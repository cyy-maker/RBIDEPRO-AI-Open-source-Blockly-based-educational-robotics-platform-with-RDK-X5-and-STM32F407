#!/bin/bash
set -euo pipefail
expected_id="${1:-}"
pc_ip="${2:-}"
envf="/home/sunrise/hg-robot/rdk_agent/.env"
cam_helper="/tmp/remote_camera_recover.sh"
if [ -z "$expected_id" ] || [ -z "$pc_ip" ]; then echo "FAILED=REMOTE_ARGS_MISSING" >&2; exit 20; fi
if [ ! -f "$envf" ]; then echo "FAILED=RDK_AGENT_ENV_MISSING" >&2; exit 21; fi
actual_id="$(grep '^ROBOT_ID=' "$envf" | tail -n 1 | cut -d= -f2- | tr -d '\r')"
echo "REMOTE_ROBOT_ID=$actual_id"
echo "EXPECTED_ROBOT_ID=$expected_id"
if [ "$actual_id" != "$expected_id" ]; then echo "FAILED=ROBOT_ID_MISMATCH" >&2; exit 22; fi
echo "PC_BACKEND_PREFLIGHT=${pc_ip}:8000"
if ! python3 - "$pc_ip" <<'PYTCP'
import socket, sys
ip = sys.argv[1]
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(4.0)
try:
    s.connect((ip, 8000))
except Exception as exc:
    print("PC_BACKEND_CONNECT_ERROR=" + str(exc))
    sys.exit(1)
finally:
    try:
        s.close()
    except Exception:
        pass
PYTCP
then
  echo "FAILED=PC_BACKEND_UNREACHABLE_FROM_RDK" >&2
  exit 26
fi
echo "PC_BACKEND_FROM_RDK=PASS"
sudo -v
stamp="$(date +%Y%m%d_%H%M%S 2>/dev/null || echo runtime)"
sudo cp -a "$envf" "${envf}.pre_classroom_connect_${stamp}" 2>/dev/null || true
if grep -q '^SERVER_HOST=' "$envf"; then
  sudo sed -i "s/^SERVER_HOST=.*/SERVER_HOST=${pc_ip}/" "$envf"
else
  printf 'SERVER_HOST=%s\n' "$pc_ip" | sudo tee -a "$envf" >/dev/null
fi
if grep -q '^SERVER_PORT=' "$envf"; then
  sudo sed -i 's/^SERVER_PORT=.*/SERVER_PORT=8000/' "$envf"
else
  printf 'SERVER_PORT=8000\n' | sudo tee -a "$envf" >/dev/null
fi
final_host="$(grep '^SERVER_HOST=' "$envf" | tail -n 1 | cut -d= -f2- | tr -d '\r')"
final_port="$(grep '^SERVER_PORT=' "$envf" | tail -n 1 | cut -d= -f2- | tr -d '\r')"
echo "FINAL_SERVER_HOST=$final_host"
echo "FINAL_SERVER_PORT=$final_port"
if [ "$final_host" != "$pc_ip" ] || [ "$final_port" != "8000" ]; then echo "FAILED=RDK_ENV_VERIFY_FAILED" >&2; exit 23; fi
sudo systemctl restart hg-agent.service
sleep 3
agent_state="$(systemctl is-active hg-agent.service 2>/dev/null || true)"
echo "AGENT_STATE=$agent_state"
if [ "$agent_state" != "active" ]; then
  sudo journalctl -u hg-agent.service -n 40 --no-pager || true
  echo "FAILED=HG_AGENT_NOT_ACTIVE" >&2
  exit 24
fi
echo "REMOTE_CONNECT_STAGE=PASS"
if [ ! -f "$cam_helper" ]; then echo "FAILED=CAMERA_HELPER_MISSING" >&2; exit 25; fi
bash "$cam_helper"
echo "REMOTE_CONNECT_AND_CAMERA=PASS"
