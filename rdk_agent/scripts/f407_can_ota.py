#!/usr/bin/env python3
"""STM32F407 CAN OTA uploader for HGRobot RDK.

Uses Linux SocketCAN only. No third-party Python packages are required.
"""

from __future__ import annotations

import argparse
import binascii
import os
import select
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple


CAN_ID_CMD = 0x700
CAN_ID_DATA = 0x701
CAN_ID_ACK = 0x702
CAN_ID_APP_BOOT = 0x710
CAN_ID_APP_BOOT_ACK = 0x711

CMD_PING_BOOT = 0x01
CMD_START_UPDATE = 0x02
CMD_COMMIT = 0x03
CMD_RUN_APP = 0x04
CMD_ABORT = 0x05
CMD_DATA = 0x10

STATUS_OK = 0x00

APP_BOOT_MAGIC = bytes([0x48, 0x47, 0x46, 0x34, 0x4F, 0x54, 0x41, 0x01])
CAN_FRAME_FMT = "=IB3x8s"
CAN_FRAME_SIZE = struct.calcsize(CAN_FRAME_FMT)
CAN_EFF_MASK = getattr(socket, "CAN_EFF_MASK", 0x1FFFFFFF)


class OtaError(RuntimeError):
    pass


def parse_u32(value: str) -> int:
    return int(value, 0)


def run_cmd(args: List[str], check: bool = True) -> subprocess.CompletedProcess:
    print("+ " + " ".join(args))
    return subprocess.run(args, text=True, check=check)


def ensure_can_up(can_name: str) -> None:
    run_cmd(["sudo", "ip", "link", "set", can_name, "down"], check=False)
    run_cmd(["sudo", "ip", "link", "set", can_name, "type", "can", "bitrate", "500000"])
    run_cmd(["sudo", "ip", "link", "set", can_name, "up"])


def service_stop() -> None:
    run_cmd(["sudo", "systemctl", "stop", "hg-agent.service"])


def service_start() -> None:
    run_cmd(["sudo", "systemctl", "start", "hg-agent.service"])


def open_can(can_name: str) -> socket.socket:
    sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    sock.bind((can_name,))
    sock.setblocking(False)
    return sock


def send_frame(sock: socket.socket, can_id: int, data: bytes) -> None:
    if len(data) > 8:
        raise ValueError("classic CAN payload cannot exceed 8 bytes")
    frame = struct.pack(CAN_FRAME_FMT, can_id, len(data), data.ljust(8, b"\x00"))
    sock.send(frame)


def recv_frame(sock: socket.socket, timeout: float) -> Optional[Tuple[int, bytes]]:
    ready, _, _ = select.select([sock], [], [], timeout)
    if not ready:
        return None
    frame = sock.recv(CAN_FRAME_SIZE)
    can_id, dlc, data = struct.unpack(CAN_FRAME_FMT, frame)
    return can_id & CAN_EFF_MASK, data[:dlc]


def read_ack(sock: socket.socket, cmd: int, timeout: float, seq: Optional[int] = None) -> Tuple[int, int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        item = recv_frame(sock, max(0.0, deadline - time.monotonic()))
        if item is None:
            break
        can_id, data = item
        if can_id != CAN_ID_ACK or len(data) < 8:
            continue
        ack_cmd = data[0]
        status = data[1]
        ack_seq = data[2] | (data[3] << 8)
        value = data[4] | (data[5] << 8) | (data[6] << 16) | (data[7] << 24)
        if ack_cmd != cmd:
            continue
        if seq is not None and ack_seq != seq:
            continue
        return status, value
    raise OtaError(f"timeout waiting ACK cmd=0x{cmd:02X}")


def wait_bootloader(sock: socket.socket, timeout: float) -> None:
    print("Waiting for F407 bootloader PING response...")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        send_frame(sock, CAN_ID_CMD, bytes([CMD_PING_BOOT]))
        try:
            status, value = read_ack(sock, CMD_PING_BOOT, 0.25)
        except OtaError:
            continue
        if status == STATUS_OK:
            print(f"Bootloader responded, app base reported: 0x{value:08X}")
            return
    raise OtaError("bootloader did not respond to PING")


def start_update(sock: socket.socket, size: int, crc: int) -> None:
    if size <= 0 or size > 0xFFFFFF:
        raise OtaError(f"firmware size out of protocol range: {size}")
    payload = bytes([
        CMD_START_UPDATE,
        size & 0xFF,
        (size >> 8) & 0xFF,
        (size >> 16) & 0xFF,
        crc & 0xFF,
        (crc >> 8) & 0xFF,
        (crc >> 16) & 0xFF,
        (crc >> 24) & 0xFF,
    ])
    print("Sending START_UPDATE...")
    send_frame(sock, CAN_ID_CMD, payload)
    status, value = read_ack(sock, CMD_START_UPDATE, 5.0)
    if status != STATUS_OK:
        raise OtaError(f"START_UPDATE rejected status=0x{status:02X}, value=0x{value:08X}")
    print(f"START_UPDATE ACK, bootloader accepted {value} bytes")


def send_data(sock: socket.socket, firmware: bytes) -> None:
    total_frames = (len(firmware) + 5) // 6
    next_progress = -1
    for seq in range(total_frames):
        chunk = firmware[seq * 6:(seq + 1) * 6].ljust(6, b"\xFF")
        payload = struct.pack("<H", seq) + chunk
        send_frame(sock, CAN_ID_DATA, payload)
        status, value = read_ack(sock, CMD_DATA, 1.0, seq=seq)
        if status != STATUS_OK:
            raise OtaError(f"DATA seq={seq} rejected status=0x{status:02X}, written={value}")
        progress = int(((seq + 1) * 100) / total_frames)
        if progress != next_progress and (progress % 5 == 0 or progress == 100):
            print(f"Progress: {progress}% ({value}/{len(firmware)} bytes)")
            next_progress = progress


def commit(sock: socket.socket, expected_crc: int) -> None:
    print("Sending COMMIT...")
    send_frame(sock, CAN_ID_CMD, bytes([CMD_COMMIT]))
    status, value = read_ack(sock, CMD_COMMIT, 5.0)
    if status != STATUS_OK:
        raise OtaError(f"COMMIT failed status=0x{status:02X}, reported_crc=0x{value:08X}")
    if value != expected_crc:
        raise OtaError(f"CRC mismatch after COMMIT: expected 0x{expected_crc:08X}, got 0x{value:08X}")
    print(f"COMMIT ACK, CRC OK: 0x{value:08X}")


def run_app(sock: socket.socket) -> None:
    print("Sending RUN_APP...")
    send_frame(sock, CAN_ID_CMD, bytes([CMD_RUN_APP]))
    status, value = read_ack(sock, CMD_RUN_APP, 2.0)
    if status != STATUS_OK:
        raise OtaError(f"RUN_APP rejected status=0x{status:02X}, app_base=0x{value:08X}")
    print(f"RUN_APP ACK, app_base=0x{value:08X}")


def request_app_reset(sock: socket.socket) -> None:
    print("Requesting current F407 App reset into bootloader...")
    send_frame(sock, CAN_ID_APP_BOOT, APP_BOOT_MAGIC)
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        item = recv_frame(sock, max(0.0, deadline - time.monotonic()))
        if item is None:
            break
        can_id, data = item
        if can_id == CAN_ID_APP_BOOT_ACK:
            print(f"App boot ACK received: {data.hex()}")
            return
    print("No App boot ACK received; continuing PING in case bootloader is already running.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload STM32F407 App firmware over CAN.")
    parser.add_argument("--bin", required=True, help="relocated F407_Chassis .bin path")
    parser.add_argument("--can", default="can0", help="SocketCAN interface, default can0")
    parser.add_argument("--app-base", type=parse_u32, default=0x08010000, help="App base address")
    parser.add_argument("--robot-stop", dest="robot_stop", action="store_true", default=True,
                        help="stop hg-agent.service before OTA, default enabled")
    parser.add_argument("--no-robot-stop", dest="robot_stop", action="store_false",
                        help="do not stop or restart hg-agent.service")
    parser.add_argument("--dry-run", action="store_true", help="print size and CRC only")
    args = parser.parse_args()

    bin_path = Path(args.bin)
    if not bin_path.is_file():
        print(f"ERROR: bin file not found: {bin_path}", file=sys.stderr)
        return 2

    firmware = bin_path.read_bytes()
    crc = binascii.crc32(firmware) & 0xFFFFFFFF
    print(f"Firmware: {bin_path}")
    print(f"Size: {len(firmware)} bytes")
    print(f"CRC32: 0x{crc:08X}")
    print(f"App base: 0x{args.app_base:08X}")

    if args.app_base != 0x08010000:
        print("WARNING: bootloader v1 expects APP_BASE 0x08010000")

    if args.dry_run:
        print("Dry-run only; no CAN frames sent.")
        return 0

    if os.name != "posix":
        print("ERROR: SocketCAN upload must run on Linux/RDK.", file=sys.stderr)
        return 2

    service_stopped = False
    try:
        if args.robot_stop:
            service_stop()
            service_stopped = True
        ensure_can_up(args.can)

        with open_can(args.can) as sock:
            request_app_reset(sock)
            wait_bootloader(sock, 5.0)
            start_update(sock, len(firmware), crc)
            send_data(sock, firmware)
            commit(sock, crc)
            run_app(sock)

        if service_stopped:
            service_start()
        print("F407 CAN OTA finished successfully.")
        return 0
    except (OtaError, OSError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: OTA failed: {exc}", file=sys.stderr)
        if service_stopped:
            print("hg-agent.service was stopped and was not restarted after failure.", file=sys.stderr)
            print("Fix the issue, rerun OTA, or recover with ST-LINK before restarting the service.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
