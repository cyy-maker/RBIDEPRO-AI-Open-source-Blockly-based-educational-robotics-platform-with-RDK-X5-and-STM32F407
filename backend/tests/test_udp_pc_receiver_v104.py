import asyncio
import socket

from app.network.udp_receiver import UdpTextReceiver, _allowed_peer, MAX_DATAGRAM


def test_peer_scopes():
    assert _allowed_peer('127.0.0.1')
    assert _allowed_peer('192.168.43.10')
    assert _allowed_peer('172.20.10.2')
    assert _allowed_peer('100.66.124.102')
    assert not _allowed_peer('8.8.8.8')
    assert not _allowed_peer('invalid')


def test_actual_loopback_packet_and_utf8():
    async def scenario():
        messages = []
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        receiver = UdpTextReceiver(messages.append, port=port, host='127.0.0.1')
        await receiver.start()
        assert receiver.status()['listening']
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            tx.sendto('华小光，你好'.encode('utf-8'), ('127.0.0.1', port))
            for _ in range(50):
                if messages:
                    break
                await asyncio.sleep(0.01)
            assert messages[0]['text'] == '华小光，你好'
            assert messages[0]['port'] == port
            assert messages[0]['delivery'] == 'UDP_DATAGRAM_RECEIVED_BY_PC'
            tx.sendto(b'x' * (MAX_DATAGRAM + 1), ('127.0.0.1', port))
            await asyncio.sleep(0.05)
            assert receiver.status()['received_count'] == 1
            assert receiver.status()['dropped_count'] == 1
        finally:
            tx.close()
            await receiver.stop()
    asyncio.run(scenario())
