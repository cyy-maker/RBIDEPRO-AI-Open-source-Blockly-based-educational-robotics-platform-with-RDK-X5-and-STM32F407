#!/bin/bash
set -euo pipefail
CAM="rbidepro-final-camera.service"
STEREO="hg-stereo.service"
health_code() {
  curl -sS -m 4 -o /tmp/rbidepro_cam_health.json -w '%{http_code}' http://127.0.0.1:8000/health 2>/dev/null || true
}
health_ok() {
  python3 - <<'PY'
import json,sys
try:
    d=json.load(open('/tmp/rbidepro_cam_health.json','r'))
    ok=(d.get('ok') is True and isinstance(d.get('frames'),int) and d.get('frames',0)>0 and float(d.get('video_fps') or 0)>=10 and isinstance(d.get('age_seconds'),(int,float)) and 0<=float(d.get('age_seconds'))<2)
    if ok:
        print('CAMERA_HEALTH_JSON='+json.dumps(d,separators=(',',':')))
        sys.exit(0)
except Exception:
    pass
sys.exit(1)
PY
}
stereo_state="$(systemctl is-active "$STEREO" 2>/dev/null || true)"
echo "STEREO_STATE=$stereo_state"
if [ "$stereo_state" = "active" ] || [ "$stereo_state" = "activating" ]; then
  echo "FAILED=STEREO_ACTIVE_REFUSE_CAMERA_RECOVERY" >&2
  exit 31
fi
if ! systemctl cat "$CAM" 2>/dev/null | grep -q '/opt/rbidepro-final/camera_boot_v4.py'; then
  echo "FAILED=V4_CAMERA_GUARD_NOT_INSTALLED" >&2
  exit 32
fi
echo "CAMERA_RECOVERY_PHASE=WAIT_EXISTING_PIPELINE"
for i in $(seq 1 6); do
  code="$(health_code)"
  if [ "$code" = "200" ] && health_ok; then
    echo "CAMERA_RECOVERY_ACTION=NONE_ALREADY_HEALTHY"
    echo "CAMERA_RECOVERY_RESULT=PASS"
    exit 0
  fi
  echo "CAMERA_WAIT_SAMPLE=$i HTTP=$code"
  sleep 2
done
echo "CAMERA_RECOVERY_ACTION=RESTART_V4_CAMERA_GUARD"
sudo systemctl reset-failed "$CAM" || true
sudo systemctl restart "$CAM"
for i in $(seq 1 45); do
  code="$(health_code)"
  if [ "$code" = "200" ] && health_ok; then
    frames1="$(python3 -c "import json; print(json.load(open('/tmp/rbidepro_cam_health.json')).get('frames',0))")"
    sleep 3
    code2="$(health_code)"
    if [ "$code2" = "200" ] && health_ok; then
      frames2="$(python3 -c "import json; print(json.load(open('/tmp/rbidepro_cam_health.json')).get('frames',0))")"
      echo "CAMERA_FRAMES=${frames1}->${frames2}"
      if [ "$frames2" -gt "$frames1" ]; then
        echo "CAMERA_RECOVERY_RESULT=PASS"
        exit 0
      fi
    fi
  fi
  if [ "$i" = "1" ] || [ "$i" = "10" ] || [ "$i" = "20" ] || [ "$i" = "30" ] || [ "$i" = "45" ]; then
    state="$(systemctl is-active "$CAM" 2>/dev/null || true)"
    echo "CAMERA_RECOVERY_WAIT_SAMPLE=$i HTTP=$code SERVICE=$state"
  fi
  sleep 2
done
echo "CAMERA_SERVICE_STATE=$(systemctl is-active "$CAM" 2>/dev/null || true)"
sudo journalctl -u "$CAM" -n 30 --no-pager || true
echo "FAILED=CAMERA_NOT_LIVE_AFTER_V4_RECOVERY" >&2
exit 33
