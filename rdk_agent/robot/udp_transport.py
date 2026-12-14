import asyncio
import socket


MAX_DATAGRAM_BYTES = 4096


class UdpTransport:

    async def send(
        self,
        target_ip: str,
        port: int,
        text: str,
    ) -> int:

        data = text.encode("utf-8")

        if len(data) > MAX_DATAGRAM_BYTES:
            raise ValueError(
                "UDP message exceeds 4096 bytes"
            )

        def _send() -> int:
            sock = socket.socket(
                socket.AF_INET,
                socket.SOCK_DGRAM,
            )

            try:
                return sock.sendto(
                    data,
                    (target_ip, int(port)),
                )
            finally:
                sock.close()

        # Python 3.10 compatible.
        # Do not use loop.sock_sendto().
        return await asyncio.to_thread(_send)


    async def receive(
        self,
        source_ip: str,
        port: int,
        timeout_s: float,
    ) -> tuple[str, str, int]:

        sock = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM,
        )

        sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1,
        )

        sock.bind(
            ("0.0.0.0", int(port))
        )

        loop = asyncio.get_running_loop()
        deadline = loop.time() + float(timeout_s)

        try:
            while True:

                remaining = deadline - loop.time()

                if remaining <= 0:
                    raise TimeoutError(
                        "UDP receive timeout"
                    )

                # Short timeout keeps cancellation responsive.
                sock.settimeout(
                    min(0.25, remaining)
                )

                try:
                    data, address = await asyncio.to_thread(
                        sock.recvfrom,
                        MAX_DATAGRAM_BYTES,
                    )

                except socket.timeout:
                    await asyncio.sleep(0)
                    continue

                remote_ip = str(address[0])
                remote_port = int(address[1])

                # Ignore packets from unexpected IPs.
                if remote_ip != source_ip:
                    continue

                text = data.decode(
                    "utf-8",
                    errors="replace",
                )

                return (
                    text,
                    remote_ip,
                    remote_port,
                )

        finally:
            sock.close()