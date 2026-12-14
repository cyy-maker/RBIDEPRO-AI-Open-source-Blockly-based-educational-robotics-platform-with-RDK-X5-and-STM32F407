import asyncio
import socket

from protocol import validate_command
from robot.udp_transport import UdpTransport


def test_udp_protocol_commands():
    validate_command({
        "block_id": "send",
        "op": "udp_send",
        "target_ip": "127.0.0.1",
        "port": 9000,
        "message": {
            "block_id": "msg",
            "kind": "text",
            "value": "hello",
        },
    })

    validate_command({
        "block_id": "recv",
        "op": "udp_receive",
        "source_ip": "127.0.0.1",
        "port": 9000,
        "timeout_s": 1,
        "variable": "message",
    })


def test_udp_loopback():
    async def scenario():
        probe = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()

        udp = UdpTransport()

        task = asyncio.create_task(
            udp.receive(
                "127.0.0.1",
                port,
                2.0,
            )
        )

        await asyncio.sleep(0.05)

        await udp.send(
            "127.0.0.1",
            port,
            "hello-udp",
        )

        text, source_ip, source_port = await task

        assert text == "hello-udp"
        assert source_ip == "127.0.0.1"
        assert source_port > 0

    asyncio.run(scenario())
