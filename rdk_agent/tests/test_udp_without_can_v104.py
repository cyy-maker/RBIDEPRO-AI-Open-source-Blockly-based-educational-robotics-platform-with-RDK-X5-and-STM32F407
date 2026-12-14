import asyncio
import socket

from robot.can_chassis import CanChassis


def test_udp_only_can_run_without_can_and_move_is_rejected():
    async def scenario():
        def no_can(*_):
            raise OSError('CAN physically disconnected')
        chassis = CanChassis('robot_01',socket_factory=no_can,ping=False)
        assert chassis.can_available is False
        events=[]

        async def emit(kind, data):
            events.append((kind, data))

        receiver=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        receiver.bind(('127.0.0.1',0))
        receiver.setblocking(False)
        port=receiver.getsockname()[1]
        try:
            program={'start_block_id':'start','program':[{
                'block_id':'udp1','op':'udp_send','target_ip':'127.0.0.1',
                'port':port,'message':{'block_id':'m1','kind':'text','value':'华小光，你好'}}]}
            await chassis.start_program(program, 'run-udp', emit)
            await asyncio.wait_for(chassis._task, timeout=2)
            data,_=await asyncio.wait_for(asyncio.get_running_loop().sock_recvfrom(receiver,1024),timeout=1)
            assert data.decode('utf-8')=='华小光，你好'
            assert any(e=='udp_sent' for e,_ in events)
            assert any(e=='program_finished' for e,_ in events)
            events.clear()
            await chassis.start_program({'start_block_id':'start','program':[
                {'block_id':'move1','op':'move','direction':'forward','distance_m':0.1}
            ]},'run-move',emit)
            assert any(e=='error' and d.get('code')=='can_unavailable' for e,d in events)
            assert not any(e=='program_started' for e,_ in events)
        finally:
            receiver.close()
    asyncio.run(scenario())


def test_udp_receive_also_can_run_without_can():
    async def scenario():
        def no_can(*_):
            raise OSError('CAN not attached')
        chassis=CanChassis('robot_01',socket_factory=no_can,ping=False)
        events=[]
        async def emit(kind,data):
            events.append((kind,data))
        socket_receiver=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        socket_receiver.bind(('127.0.0.1',0))
        port=socket_receiver.getsockname()[1]
        socket_receiver.close()
        program={'start_block_id':'start','program':[
            {'block_id':'rx1','op':'udp_receive','source_ip':'127.0.0.1',
             'port':port,'timeout_s':1.5,'variable':'msg'}]}
        await chassis.start_program(program,'run-udp-rx',emit)
        await asyncio.sleep(0.08)
        tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            tx.sendto('收到，华小光'.encode('utf-8'),('127.0.0.1',port))
            await asyncio.wait_for(chassis._task,timeout=2)
            assert any(k=='udp_received' and d.get('text')=='收到，华小光' for k,d in events)
            assert chassis.variables.get('msg')=='收到，华小光'
        finally:tx.close()
    asyncio.run(scenario())
