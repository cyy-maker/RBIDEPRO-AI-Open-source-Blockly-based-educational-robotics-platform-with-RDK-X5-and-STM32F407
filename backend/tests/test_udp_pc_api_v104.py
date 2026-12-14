import socket
import time
from fastapi.testclient import TestClient
from app.main import app


def test_api_status_is_true_packet_receiver(monkeypatch):
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv('RBIDE_UDP_RECEIVE_PORT',str(port))
    with TestClient(app) as client:
        res=client.get('/api/network/udp/status')
        assert res.status_code==200
        assert res.json()['listening'] is True
        assert res.json()['port']==port
        assert client.get('/api/health').json()['udp_receive_revision']=='V1'
        tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            tx.sendto('华小光，你好'.encode('utf-8'),('127.0.0.1',port))
        finally:tx.close()
        for _ in range(50):
            info=client.get('/api/network/udp/status').json()
            if info['received_count']: break
            time.sleep(.01)
        assert info['received_count']==1
        assert info['last_received']['text']=='华小光，你好'
        assert info['last_received']['delivery']=='UDP_DATAGRAM_RECEIVED_BY_PC'
