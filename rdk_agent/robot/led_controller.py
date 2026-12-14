import asyncio
import logging
import math
import os
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


logger = logging.getLogger(__name__)


class LedPwmError(RuntimeError):
    pass


@dataclass(frozen=True)
class LedPwmMapping:
    led: int
    board_pin: int
    controller: str
    channel: int
    active_high: bool = True


@dataclass
class _PwmChannel:
    mapping: LedPwmMapping
    chip_path: Path
    pwm_path: Path
    exported_by_us: bool
    period_ns: int


# PWM 通道、板载引脚和有效极性属于硬件映射；移植时必须核对实际接线。
# PWM channels, board pins and polarity are hardware mappings; verify them when porting.
class LedController:
    """RDK X5 LED controller using Linux PWM sysfs. RBIDE_LED_OFF_RELIABLE_V6"""

    DEFAULT_PERIOD_NS = 2_000_000
    DEFAULT_BREATHE_PERIOD_S = 2.5
    BREATHE_UPDATE_S = 0.03
    BREATHE_GAMMA = 1.8

    # Board-level evidence from the previous RDK LED wiring:
    # LED brightness was driven directly by PWM duty on BOARD 29/31/32, so
    # active_high preserves the confirmed Blockly brightness semantics.
    DEFAULT_MAPPINGS = {
        1: LedPwmMapping(1, 29, "34140000", 0, active_high=True),
        2: LedPwmMapping(2, 31, "34140000", 1, active_high=True),
        3: LedPwmMapping(3, 32, "34170000", 0, active_high=True),
    }
    PINS = {led: mapping.board_pin for led, mapping in DEFAULT_MAPPINGS.items()}

    def __init__(
        self,
        sysfs_root: str | Path = "/sys/class/pwm",
        mappings: dict[int, LedPwmMapping] | None = None,
        write_observer: Callable[[Path, str], None] | None = None,
    ) -> None:
        self._sysfs_root = Path(sysfs_root)
        self._mappings = self._apply_env_polarity(mappings or self.DEFAULT_MAPPINGS)
        self._write_observer = write_observer
        self._channels: dict[int, _PwmChannel] = {}
        self._locks: dict[int, asyncio.Lock] = {
            led: asyncio.Lock() for led in self._mappings
        }
        # Separate command locks serialize user requests without blocking the
        # periodic breathe task's short PWM-write lock.
        self._command_locks: dict[int, asyncio.Lock] = {
            led: asyncio.Lock() for led in self._mappings
        }
        self._breathe_tasks: dict[int, asyncio.Task] = {}
        self._breathe_tokens: dict[int, int] = {led: 0 for led in self._mappings}
        self._brightness: dict[int, float] = {led: 0.0 for led in self._mappings}

    @property
    def available(self) -> bool:
        return self._sysfs_root.exists()

    def _apply_env_polarity(
        self,
        mappings: dict[int, LedPwmMapping],
    ) -> dict[int, LedPwmMapping]:
        result: dict[int, LedPwmMapping] = {}
        default = os.getenv("LED_PWM_POLARITY", "").strip().lower()
        for led, mapping in mappings.items():
            value = (
                os.getenv(f"LED{led}_PWM_POLARITY", default)
                or os.getenv(f"LED{led}_ACTIVE_LOW", "")
            ).strip().lower()
            if value in {"active_low", "low", "inverted", "inversed", "1", "true", "yes"}:
                result[led] = LedPwmMapping(
                    mapping.led,
                    mapping.board_pin,
                    mapping.controller,
                    mapping.channel,
                    active_high=False,
                )
            elif value in {"active_high", "high", "normal", "0", "false", "no", ""}:
                result[led] = mapping
            else:
                logger.warning(
                    "Ignoring invalid LED%d polarity %r; using %s",
                    led,
                    value,
                    "active_high" if mapping.active_high else "active_low",
                )
                result[led] = mapping
        return result

    def _validate_led(self, led: int) -> int:
        if led not in self._mappings:
            raise ValueError("LED must be 1, 2 or 3")
        return led

    def _find_chip(self, controller: str) -> Path:
        if not self._sysfs_root.exists():
            raise LedPwmError(
                f"PWM sysfs root not found: {self._sysfs_root}. "
                "Install LED PWM permissions or check the kernel PWM driver."
            )

        controller = controller.lower()
        for chip in sorted(self._sysfs_root.glob("pwmchip*"), key=self._chip_sort_key):
            if not chip.is_dir():
                continue
            haystack = "\n".join(self._chip_identity(chip)).lower()
            if controller in haystack or f"pwm@{controller}" in haystack:
                return chip

        raise LedPwmError(
            f"PWM controller {controller} not found under {self._sysfs_root}"
        )

    @staticmethod
    def _chip_sort_key(path: Path) -> tuple[int, str]:
        suffix = path.name.removeprefix("pwmchip")
        return (int(suffix) if suffix.isdigit() else 9999, path.name)

    def _chip_identity(self, chip: Path) -> list[str]:
        identity = [
            str(chip),
            str(chip.resolve(strict=False)),
            str((chip / "device").resolve(strict=False)),
        ]
        for relative in (
            "name",
            "uevent",
            "device/uevent",
            "device/of_node/full_name",
            "device/of_node/name",
            "device/modalias",
        ):
            path = chip / relative
            if path.is_file():
                with suppress(OSError, UnicodeDecodeError):
                    identity.append(path.read_text(encoding="ascii", errors="ignore"))
        return identity

    def _channel(self, led: int) -> _PwmChannel:
        led = self._validate_led(led)
        if led in self._channels:
            return self._channels[led]

        mapping = self._mappings[led]
        chip_path = self._find_chip(mapping.controller)
        pwm_path = chip_path / f"pwm{mapping.channel}"
        exported_by_us = False

        if not pwm_path.exists():
            self._write_text(
                chip_path / "export",
                str(mapping.channel),
                (
                    f"export LED{led} PWM controller={mapping.controller} "
                    f"channel={mapping.channel}"
                ),
            )
            exported_by_us = True
            self._wait_for_path(
                pwm_path,
                (
                    f"LED{led} PWM controller={mapping.controller} "
                    f"channel={mapping.channel}"
                ),
            )

        period_ns = self._read_int(pwm_path / "period", f"read LED{led} PWM period")
        channel = _PwmChannel(mapping, chip_path, pwm_path, exported_by_us, period_ns)
        if exported_by_us or channel.period_ns <= 0:
            self._set_period(channel, self.DEFAULT_PERIOD_NS)
        self._channels[led] = channel
        return channel

    def _wait_for_path(self, path: Path, description: str) -> None:
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if path.exists():
                return
            time.sleep(0.02)
        raise LedPwmError(f"Timed out waiting for {description}: {path}")

    def _read_int(self, path: Path, description: str) -> int:
        try:
            return int(path.read_text(encoding="ascii").strip())
        except OSError as exc:
            message = f"Failed to {description} at {path}: {exc}"
            logger.error(message)
            raise LedPwmError(message) from exc
        except ValueError as exc:
            message = f"Invalid integer while trying to {description} at {path}"
            logger.error(message)
            raise LedPwmError(message) from exc

    def _write_text(self, path: Path, value: str, description: str) -> None:
        try:
            if self._write_observer is not None:
                self._write_observer(path, value)
            path.write_text(value, encoding="ascii")
        except OSError as exc:
            message = f"Failed to {description} at {path}: {exc}"
            logger.error(message)
            raise LedPwmError(message) from exc

    def _write_int(self, path: Path, value: int, description: str) -> None:
        self._write_text(path, str(int(value)), description)

    def _set_period(self, channel: _PwmChannel, period_ns: int) -> None:
        period_ns = max(1, int(period_ns))
        led = channel.mapping.led
        # A newly exported PWM may have period=0 and is already disabled.
        # Avoid an unnecessary enable=0 write before initializing the period.
        if self._read_int(channel.pwm_path / "enable", f"read LED{led} enable"):
            self._write_int(channel.pwm_path / "enable", 0, f"disable LED{led} PWM before period update")
        # Linux PWM sysfs requires a valid period BEFORE writing any duty_cycle
        # on freshly exported channels whose initial period is zero.
        old_period = self._read_int(channel.pwm_path / "period", f"read LED{led} old period")
        old_duty = self._read_int(channel.pwm_path / "duty_cycle", f"read LED{led} old duty")
        if old_period == 0:
            self._write_int(channel.pwm_path / "period", period_ns, f"set LED{led} initial PWM period")
        else:
            if old_duty > period_ns:
                self._write_int(channel.pwm_path / "duty_cycle", 0, f"clear LED{led} old PWM duty")
            self._write_int(channel.pwm_path / "period", period_ns, f"set LED{led} PWM period")
        self._write_int(channel.pwm_path / "duty_cycle", 0, f"clear LED{led} PWM duty")
        channel.period_ns = period_ns

    def _brightness_to_duty(self, mapping: LedPwmMapping, brightness: float, period_ns: int) -> int:
        brightness = max(0.0, min(100.0, float(brightness)))
        raw_duty = int(round(period_ns * brightness / 100.0))
        if not mapping.active_high:
            raw_duty = period_ns - raw_duty
        return max(0, min(period_ns, raw_duty))

    async def set_brightness(
        self,
        led: int,
        brightness: float,
    ) -> None:
        led = self._validate_led(led)
        brightness = max(0.0, min(100.0, float(brightness)))
        # A new on/off command must await full cancellation of the previous
        # breathe loop.  This remains atomic even under rapid UI commands.
        async with self._command_locks[led]:
            await self._cancel_breathe(led)
            async with self._locks[led]:
                self._set_brightness_locked(led, brightness)
            logger.info("LED%d brightness command done: %.1f%%", led, brightness)

    async def on(self, led: int, brightness: float = 100.0) -> None:
        await self.set_brightness(led, brightness)

    async def off(self, led: int) -> None:
        await self.set_brightness(led, 0.0)

    def _set_brightness_locked(self, led: int, brightness: float) -> None:
        channel = self._channel(led)
        period_ns = max(1, channel.period_ns)
        duty_ns = self._brightness_to_duty(channel.mapping, brightness, period_ns)
        # RDK X5's PWM output can stay faintly lit at duty_cycle=0 while
        # enable=1.  The field-verified standalone sweep ended by disabling
        # PWM; use the same OFF semantics in the production Agent.
        if brightness <= 0.0:
            self._write_int(
                channel.pwm_path / "duty_cycle", 0,
                f"set LED{led} PWM duty to 0 before OFF",
            )
            self._write_int(
                channel.pwm_path / "enable", 0,
                f"fully disable LED{led} PWM output",
            )
            expected_enable, expected_duty = 0, 0
        else:
            self._write_int(
                channel.pwm_path / "duty_cycle", duty_ns,
                f"set LED{led} PWM duty to {duty_ns}/{period_ns}",
            )
            self._write_int(
                channel.pwm_path / "enable", 1,
                f"enable LED{led} PWM output",
            )
            expected_enable, expected_duty = 1, duty_ns
        actual_enable = self._read_int(channel.pwm_path / "enable", f"verify LED{led} enable")
        actual_duty = self._read_int(channel.pwm_path / "duty_cycle", f"verify LED{led} duty")
        if actual_enable != expected_enable or actual_duty != expected_duty:
            raise LedPwmError(
                f"LED{led} PWM readback mismatch: enable {actual_enable}/{expected_enable}, "
                f"duty {actual_duty}/{expected_duty}"
            )
        self._brightness[led] = brightness

    async def breathe(
        self,
        led: int,
        period_s: float | None = None,
    ) -> None:
        led = self._validate_led(led)
        if period_s is None:
            period_s = float(
                os.getenv(
                    "LED_BREATHE_PERIOD_S",
                    str(self.DEFAULT_BREATHE_PERIOD_S),
                )
            )
        period_s = max(0.2, min(20.0, float(period_s)))

        async with self._command_locks[led]:
            await self._cancel_breathe(led)
            async with self._locks[led]:
                # Begin the new breathe cycle from a known fully-OFF state.
                self._set_brightness_locked(led, 0.0)
            self._breathe_tokens[led] += 1
            token = self._breathe_tokens[led]
            self._breathe_tasks[led] = asyncio.create_task(
                self._breathe_loop(led, period_s, token),
                name=f"led-breathe-{led}",
            )
            logger.info("LED%d breathe started: %.2fs", led, period_s)

    async def stop_breathe(self, led: int) -> None:
        # Stop-breathe intentionally turns the LED fully off instead of
        # freezing an arbitrary mid-breathe duty cycle.
        await self.set_brightness(led, 0.0)

    async def _cancel_breathe(self, led: int) -> None:
        self._breathe_tokens[led] += 1
        task = self._breathe_tasks.pop(led, None)
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _breathe_loop(
        self,
        led: int,
        period_s: float,
        token: int,
    ) -> None:
        half_period = period_s / 2.0
        steps = max(1, int(round(half_period / self.BREATHE_UPDATE_S)))
        delay = half_period / steps

        try:
            while self._breathe_tokens.get(led) == token:
                for step in range(steps + 1):
                    if self._breathe_tokens.get(led) != token:
                        return
                    value = self._breathe_value(step / steps)
                    async with self._locks[led]:
                        self._set_brightness_locked(led, value)
                    await asyncio.sleep(delay)

                for step in range(steps - 1, -1, -1):
                    if self._breathe_tokens.get(led) != token:
                        return
                    value = self._breathe_value(step / steps)
                    async with self._locks[led]:
                        self._set_brightness_locked(led, value)
                    await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("LED%d breathe task failed", led)
            raise

    def _breathe_value(self, position: float) -> float:
        position = max(0.0, min(1.0, position))
        smooth = (1.0 - math.cos(math.pi * position)) / 2.0
        return 100.0 * (smooth ** self.BREATHE_GAMMA)

    async def all_off(self) -> None:
        # Serialize shutdown with all in-flight LED commands and breath loops.
        for led in list(self._mappings):
            async with self._command_locks[led]:
                await self._cancel_breathe(led)
                if led in self._channels:
                    async with self._locks[led]:
                        self._set_brightness_locked(led, 0.0)

    async def cleanup(self) -> None:
        await self.all_off()
        for led, channel in list(self._channels.items()):
            with suppress(LedPwmError):
                self._write_int(
                    channel.pwm_path / "enable",
                    0,
                    f"disable LED{led} PWM during cleanup",
                )
            if channel.exported_by_us:
                with suppress(LedPwmError):
                    self._write_text(
                        channel.chip_path / "unexport",
                        str(channel.mapping.channel),
                        (
                            f"unexport LED{led} PWM controller="
                            f"{channel.mapping.controller} channel={channel.mapping.channel}"
                        ),
                    )
        self._channels.clear()

    def snapshot(self) -> dict[int, float]:
        return dict(self._brightness)
