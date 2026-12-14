"""V10.2 regression: full simulation reset cannot leave old pose/actuator state."""
import asyncio
from app.models.ir import RobotIR
from app.simulator.adapter import SimulatorRobotAdapter


def test_sim_reset_reinitializes_all_public_state_and_buffers():
    async def run():
        sim = SimulatorRobotAdapter('robot_sim_01')
        ir = RobotIR.model_validate({
            'version': 1, 'robot_id': 'robot_sim_01', 'start_block_id': 'begin',
            'program': [
                {'op': 'servo', 'joint': 1, 'angle_deg': 60, 'block_id': 'joint'},
                {'op': 'led_set', 'led': 2, 'brightness': 100, 'block_id': 'led'},
                {'op': 'move', 'direction': 'forward', 'distance_m': .15, 'block_id': 'move'},
            ],
        })
        await sim.start_program(ir, 'reset-regression')
        await asyncio.wait_for(sim._task, 4)
        assert sim.x > 0 and sim.joints[0] == 60 and sim.leds[2] == 100
        assert len(sim.trail) > 1
        await sim.reset()
        frame = sim.telemetry()
        assert [frame['x'], frame['y'], frame['yaw'], frame['vx'], frame['vy'], frame['wz']] == [0] * 6
        assert frame['joints'] == [90] * 3
        assert frame['leds'] == {'1': 0, '2': 0, '3': 0}
        assert frame['path'] == [] and frame['target'] is None
        assert frame['trail'] == [{'x': 0, 'y': 0}]
        assert frame['run_id'] is None
        assert frame['program_state'] == 'stopped'
        assert len(frame['lidar_scan']) == 36 and len(frame['depth_grid']) == 8
        await sim.close()
    asyncio.run(run())
