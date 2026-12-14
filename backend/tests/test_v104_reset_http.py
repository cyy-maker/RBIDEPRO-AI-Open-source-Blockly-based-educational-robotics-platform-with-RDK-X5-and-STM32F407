"""Never regress to GET /reset: the default request() method is GET."""
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app


def test_reset_route_is_post_only_and_returns_zero_state():
    with TestClient(app) as client:
        run = client.post('/api/program/run', json={
            'target': 'SIM', 'robot_id': 'robot_sim_01',
            'program': {'version': 1, 'robot_id': 'robot_sim_01',
                        'start_block_id': 'start', 'program': [
                            {'op':'move', 'direction':'forward', 'distance_m': 0.5,
                             'block_id':'move'}]}
        })
        assert run.status_code == 200, run.text
        assert client.get('/api/robots/robot_sim_01/reset').status_code in (404, 405)
        reset = client.post('/api/robots/robot_sim_01/reset')
        assert reset.status_code == 200, reset.text
        data = reset.json()
        assert data['source'] == 'simulation'
        assert data['program_state'] == 'stopped'
        assert data['x'] == data['y'] == data['yaw'] == 0
        assert data['reset_epoch'] >= 1
        assert client.get('/api/health').json()['sim_reset_revision'] == 'V10.4'


def test_frontend_reset_client_explicitly_uses_post():
    repo = Path(__file__).resolve().parents[2]
    src = (repo / 'frontend/src/services/api.ts').read_text(encoding='utf-8')
    assert "request<Telemetry>(`/api/robots/${id}/reset`, undefined, 'POST')" in src
