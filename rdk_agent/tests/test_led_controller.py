import asyncio
import errno
import shutil
import tempfile
import unittest
from pathlib import Path

from robot.led_controller import LedController, LedPwmError, LedPwmMapping


# Field-tested V9 driver uses 2 ms. Assert that contract without changing PWM.
PERIOD_NS = 2_000_000


class FakePwmSysfs:
    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.writes: list[tuple[str, str]] = []
        self.exports: list[tuple[str, int]] = []
        self.unexports: list[tuple[str, int]] = []

    def close(self) -> None:
        self.tmp.cleanup()

    def add_chip(self, number: int, controller: str) -> Path:
        chip = self.root / f"pwmchip{number}"
        chip.mkdir()
        (chip / "name").write_text(f"{controller}.pwm", encoding="ascii")
        (chip / "export").write_text("", encoding="ascii")
        (chip / "unexport").write_text("", encoding="ascii")
        return chip

    def add_channel(self, chip: Path, channel: int, period: int = PERIOD_NS) -> Path:
        pwm = chip / f"pwm{channel}"
        pwm.mkdir(exist_ok=True)
        (pwm / "period").write_text(str(period), encoding="ascii")
        (pwm / "duty_cycle").write_text("0", encoding="ascii")
        (pwm / "enable").write_text("0", encoding="ascii")
        (pwm / "polarity").write_text("normal", encoding="ascii")
        return pwm

    def observer(self, path: Path, value: str) -> None:
        self.writes.append((self.rel(path), value))
        if path.name == "export":
            channel = int(value)
            self.exports.append((path.parent.name, channel))
            self.add_channel(path.parent, channel)
        elif path.name == "unexport":
            channel = int(value)
            self.unexports.append((path.parent.name, channel))
            shutil.rmtree(path.parent / f"pwm{channel}", ignore_errors=True)

    def rel(self, path: Path) -> str:
        return str(path.relative_to(self.root)).replace("\\", "/")

    def read_int(self, chip: int, channel: int, name: str) -> int:
        return int(
            (self.root / f"pwmchip{chip}" / f"pwm{channel}" / name).read_text(
                encoding="ascii"
            )
        )


class LedControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fs = FakePwmSysfs()
        self.chip_34140000 = self.fs.add_chip(5, "34140000")
        self.chip_34170000 = self.fs.add_chip(11, "34170000")

    def tearDown(self) -> None:
        self.fs.close()

    def controller(self) -> LedController:
        return LedController(self.fs.root, write_observer=self.fs.observer)

    def test_pwm_mapping_uses_controller_identity_not_pwmchip_number(self) -> None:
        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)
            await leds.set_brightness(2, 80)
            await leds.set_brightness(3, 20)

            self.assertEqual(self.fs.read_int(5, 0, "duty_cycle"), 400_000)
            self.assertEqual(self.fs.read_int(5, 1, "duty_cycle"), 1_600_000)
            self.assertEqual(self.fs.read_int(11, 0, "duty_cycle"), 400_000)
            self.assertEqual(
                self.fs.exports,
                [("pwmchip5", 0), ("pwmchip5", 1), ("pwmchip11", 0)],
            )

        asyncio.run(scenario())

    def test_duty_calculation_for_20_and_80_percent(self) -> None:
        leds = self.controller()
        active_high = LedController.DEFAULT_MAPPINGS[1]
        active_low = LedPwmMapping(1, 29, "34140000", 0, active_high=False)

        self.assertEqual(leds._brightness_to_duty(active_high, 20, PERIOD_NS), 400_000)
        self.assertEqual(leds._brightness_to_duty(active_high, 80, PERIOD_NS), 1_600_000)
        self.assertEqual(leds._brightness_to_duty(active_low, 20, PERIOD_NS), 1_600_000)
        self.assertEqual(leds._brightness_to_duty(active_low, 80, PERIOD_NS), 400_000)

    def test_zero_period_initialization_sets_period_before_duty(self) -> None:
        self.fs.add_channel(self.chip_34140000, 0, period=0)

        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)

        asyncio.run(scenario())

        writes = self.fs.writes
        expected = [
            ("pwmchip5/pwm0/period", str(PERIOD_NS)),
            ("pwmchip5/pwm0/duty_cycle", "0"),
            ("pwmchip5/pwm0/duty_cycle", "400000"),
            ("pwmchip5/pwm0/enable", "1"),
        ]
        positions = [writes.index(item) for item in expected]
        self.assertEqual(positions, sorted(positions))

    def test_on_off_breathe_switch_cancels_old_task(self) -> None:
        async def scenario() -> None:
            leds = self.controller()
            leds.BREATHE_UPDATE_S = 0.02

            await leds.on(1)
            self.assertEqual(self.fs.read_int(5, 0, "duty_cycle"), PERIOD_NS)

            await leds.breathe(1, 0.2)
            await asyncio.sleep(0.07)
            self.assertTrue(leds._breathe_tasks)

            await leds.off(1)
            self.assertEqual(self.fs.read_int(5, 0, "duty_cycle"), 0)
            self.assertEqual(leds.snapshot()[1], 0.0)
            self.assertFalse(leds._breathe_tasks)

            await asyncio.sleep(0.12)
            self.assertEqual(self.fs.read_int(5, 0, "duty_cycle"), 0)

        asyncio.run(scenario())

    def test_three_channels_are_independent(self) -> None:
        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)
            await leds.set_brightness(2, 80)
            await leds.set_brightness(3, 20)

            await leds.set_brightness(2, 0)

            self.assertEqual(self.fs.read_int(5, 0, "duty_cycle"), 400_000)
            self.assertEqual(self.fs.read_int(5, 1, "duty_cycle"), 0)
            self.assertEqual(self.fs.read_int(11, 0, "duty_cycle"), 400_000)

        asyncio.run(scenario())

    def test_repeated_control_does_not_export_again(self) -> None:
        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)
            await leds.set_brightness(1, 80)

        asyncio.run(scenario())

        self.assertEqual(self.fs.exports, [("pwmchip5", 0)])

    def test_restart_reuses_existing_sysfs_channel_without_unexport(self) -> None:
        self.fs.add_channel(self.chip_34140000, 0)

        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)
            await leds.cleanup()

        asyncio.run(scenario())

        self.assertEqual(self.fs.exports, [])
        self.assertEqual(self.fs.unexports, [])

    def test_cleanup_unexports_only_channels_exported_by_this_controller(self) -> None:
        async def scenario() -> None:
            leds = self.controller()
            await leds.set_brightness(1, 20)
            await leds.cleanup()

        asyncio.run(scenario())

        self.assertEqual(self.fs.unexports, [("pwmchip5", 0)])

    def test_permission_failure_reports_clear_pwm_error(self) -> None:
        def fail_export(path: Path, value: str) -> None:
            if path.name == "export":
                raise PermissionError("permission denied")

        async def scenario() -> None:
            leds = LedController(self.fs.root, write_observer=fail_export)
            with self.assertRaisesRegex(
                LedPwmError,
                r"export LED1 PWM controller=34140000 channel=0.*permission denied",
            ):
                await leds.set_brightness(1, 20)

        asyncio.run(scenario())

    def test_busy_export_reports_clear_pwm_error(self) -> None:
        def fail_export(path: Path, value: str) -> None:
            if path.name == "export":
                raise OSError(errno.EBUSY, "Device or resource busy")

        async def scenario() -> None:
            leds = LedController(self.fs.root, write_observer=fail_export)
            with self.assertRaisesRegex(
                LedPwmError,
                r"export LED1 PWM controller=34140000 channel=0.*Device or resource busy",
            ):
                await leds.set_brightness(1, 20)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
