"""Receive *actual* UDP packets addressed to this Windows backend.

The receiver never executes payloads or treats a sender event as delivery proof.
Only the local backend's existing WebSocket feed relays text to the UI.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timezone
import ipaddress
import logging
import os
import socket
from typing import Callable

MAX_DATAGRAM = 4096
DEFAULT_PORT = 9000
_ALLOWED_SHARED = ipaddress.ip_network('100.64.0.0/10')  # tailnet, if used


def _allowed_peer(source: str) -> bool:
    try:
        addr = ipaddress.ip_address(source)
    except ValueError:
        return False
    return isinstance(addr, ipaddress.IPv4Address) and (
        addr.is_private or addr.is_loopback or addr in _ALLOWED_SHARED
    )


class _Protocol(asyncio.DatagramProtocol):
    def __init__(self, receiver: 'UdpTextReceiver') -> None:
        self.receiver = receiver

    def datagram_received(self, data: bytes, address: tuple[str, int]) -> None:
        self.receiver.on_packet(data, address)

    def error_received(self, error: Exception) -> None:
        logging.warning('RBIDEPRO_UDP_RECEIVER_SOCKET_ERROR=%s', error)


class UdpTextReceiver:
    def __init__(self, notify: Callable[[dict], None], port: int = DEFAULT_PORT, host: str = '0.0.0.0') -> None:
        self.notify = notify
        self.port = int(port)
        self.host = host
        self.transport: asyncio.DatagramTransport | None = None
        self.error: str | None = None
        self.received_count = 0
        self.dropped_count = 0
        self.history: deque[dict] = deque(maxlen=50)

    async def start(self) -> None:
        if self.transport:
            return
        if not (1 <= self.port <= 65535):
            self.error = 'INVALID_UDP_PORT'
            return
        try:
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: _Protocol(self), local_addr=(self.host, self.port), family=socket.AF_INET
            )
            self.transport = transport
            self.error = None
            logging.info('RBIDEPRO_UDP_RECEIVER=LISTENING %s:%d', self.host, self.port)
        except OSError as exc:
            self.error = f'UDP_PORT_BIND_FAILED: {type(exc).__name__}: {exc}'
            logging.warning('RBIDEPRO_UDP_RECEIVER=%s', self.error)

    def on_packet(self, data: bytes, address: tuple[str, int]) -> None:
        ip, sender_port = str(address[0]), int(address[1])
        if not _allowed_peer(ip) or len(data) == 0 or len(data) > MAX_DATAGRAM:
            self.dropped_count += 1
            return
        text = data.decode('utf-8', errors='replace')
        self.received_count += 1
        event = {
            'robot_id': 'robot_01',
            'seq': self.received_count,
            'source_ip': ip,
            'source_port': sender_port,
            'port': self.port,
            'text': text,
            'received_at': datetime.now(timezone.utc).isoformat(),
            'delivery': 'UDP_DATAGRAM_RECEIVED_BY_PC',
        }
        self.history.append(event)
        try:
            self.notify(event)
        except Exception:
            logging.exception('RBIDEPRO_UDP_UI_NOTIFICATION_FAILED')

    def status(self) -> dict:
        last = self.history[-1] if self.history else None
        addresses = set()
        try:
            for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = entry[4][0]
                if _allowed_peer(ip) and ip != '127.0.0.1':
                    addresses.add(ip)
        except OSError:
            pass
        return {
            'listening': self.transport is not None,
            'bind_host': self.host,
            'port': self.port,
            'received_count': self.received_count,
            'dropped_count': self.dropped_count,
            'last_received': last,
            'recent': list(self.history)[-20:],
            'ipv4_candidates': sorted(addresses),
            'error': self.error,
        }

    async def stop(self) -> None:
        if self.transport is not None:
            self.transport.close()
            self.transport = None
            await asyncio.sleep(0)


def configured_udp_port() -> int:
    try:
        return int(os.getenv('RBIDE_UDP_RECEIVE_PORT', str(DEFAULT_PORT)))
    except ValueError:
        return -1
