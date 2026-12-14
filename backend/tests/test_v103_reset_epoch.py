"""Regression for reset while SIM run is active and out-of-order delivery."""
import asyncio
from app.models.ir import RobotIR
from app.simulator.adapter import SimulatorRobotAdapter


def test_sim_epoch_hard_reset_during_motion():
    async def run():
        sim = SimulatorRobotAdapter('robot_sim_01')
        try:
            before = sim.telemetry()
            assert before['reset_epoch'] == 0
            assert before['sim_instance']
            ir = RobotIR.model_validate({
                'version': 1, 'robot_id': 'robot_sim_01', 'start_block_id': 'start',
                'program': [
                    {'op': 'servo', 'joint': 1, 'angle_deg': 45, 'block_id': 'joint'},
                    {'op': 'led_set', 'led': 2, 'brightness': 90, 'block_id': 'led'},
                    {'op': 'move', 'direction': 'forward', 'distance_m': 1.0, 'block_id': 'move'}
                ],
            })
            await sim.start_program(ir, 'session-before-reset')
            await asyncio.sleep(.2)
            active = sim.telemetry()
            assert active['reset_epoch'] == 0
            assert active['program_state'] == 'running'
            assert active['x'] > 0
            await sim.reset()
            reset = sim.telemetry()
            assert reset['reset_epoch'] == 1
            assert reset['sim_instance'] == before['sim_instance']
            assert reset['program_state'] == 'stopped'
            assert reset['run_id'] is None
            assert reset['x'] == reset['y'] == reset['yaw'] == 0
            assert reset['vx'] == reset['vy'] == reset['wz'] == 0
            assert reset['joints'] == [90, 90, 90]
            assert reset['leds'] == {'1': 0, '2': 0, '3': 0}
            assert reset['path'] == [] and reset['trail'] == [{'x': 0, 'y': 0}]
            await asyncio.sleep(.3)
            after = sim.telemetry()
            assert after['reset_epoch'] == 1
            assert after['x'] == 0 and after['program_state'] == 'stopped'
            await sim.reset()
            assert sim.telemetry()['reset_epoch'] == 2
        finally:
            await sim.close()

    asyncio.run(run())
