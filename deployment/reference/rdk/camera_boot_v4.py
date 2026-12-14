#!/usr/bin/env python3
"""Bounded single-robot camera / ToF repair, motor power physically OFF."""
import collections
import datetime as dt
import json
import math
import os
import re
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PC='http://192.168.127.100:8000'
ROBOT='/api/robots/robot_01'
CAM='http://127.0.0.1:8000/health'
AGENT='hg-agent.service'
CAM_UNITS=['hg-v5-camera.service','hg-v5-codec.service','hg-v5-viewer.service']
FACE_UNITS=['hg-face.service','hg-face-filter.service']
DIRECTIONS=['left_distance','right_distance','rear_distance']
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def say(s): print(s,flush=True)
def cmd(*args,timeout=15):
    return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
def checked(*args,timeout=30):
    p=cmd(*args,timeout=timeout)
    if p.returncode: raise RuntimeError('COMMAND_FAILED '+args[0]+' '+p.stdout[-1000:])
    return p.stdout

def http(url,timeout=2):
    try:
        with OPENER.open(url,timeout=timeout) as r:
            status=r.status; server=r.headers.get('Server',''); raw=r.read(65536)
    except urllib.error.HTTPError as e:
        with e:
            status=e.code; server=e.headers.get('Server',''); raw=e.read(65536)
    except (OSError,urllib.error.URLError,ValueError) as e:
        return 0,'',None,str(e)[:240]
    text=raw.decode('utf-8','replace')
    try: value=json.loads(text)
    except ValueError: value=None
    return status,server,value,text[:350]

def active(u): return cmd('systemctl','is-active',u).stdout.strip()=='active'
def safe_storage():
    p=checked('findmnt','-n','-o','SOURCE,FSTYPE,OPTIONS','/')
    if not re.search(r'\bext4\s+rw(?:,|\s|$)',p): raise RuntimeError('ROOT_NOT_RW_EXT4')
    log=checked('dmesg',timeout=10)
    if re.search(r'(?im)(?:mmc[^\n]*error -\d+|Buffer I/O error[^\n]*mmc|I/O error, dev mmc|EXT4-fs error|Aborting journal|Remounting filesystem read-only)',log):
        raise RuntimeError('STORAGE_ERRORS_PRESENT')

def health(label):
    code,server,d,text=http(CAM)
    match=isinstance(d,dict) and d.get('camera')=='imx219' and d.get('pipeline')=='native_hobot_mipi_cam_shared_mem_hobot_codec' and d.get('encode_backend')=='native_ros_hobot_codec'
    if match:
        keys=['ok','frames','age_seconds','video_fps','ros_callback_count','bridge_accepted_frames','bridge_rejected_frames','bridge_accept_rate','last_rejected_tail_hex','model_ai_fps']
        say(label+' HTTP='+str(code)+' '+json.dumps({k:d.get(k) for k in keys}))
    else: say(label+' HTTP='+str(code)+' SERVER='+server+' BODY='+text.replace('\n',' ')[:350])
    return code,d if match else None

def camera_window(seconds=12):
    first=None; last=None; good=0; begin=time.monotonic()
    while time.monotonic()-begin<seconds:
        code,d=health('CAMERA_SAMPLE')
        if code==200 and d and d.get('ok') is True and isinstance(d.get('frames'),int) and isinstance(d.get('age_seconds'),(float,int)) and 0<=d['age_seconds']<2:
            n=d['frames']
            if first is None: first=n
            if last is not None and n<=last: first=n; good=0
            last=n;good+=1
            if good>=4 and last-first>=15 and time.monotonic()-begin>=5:
                say('CAMERA_FRAME_PROGRESSION=%d'%(last-first)); return True
        else: first=last=None;good=0
        time.sleep(1.5)
    return False

def listeners(port=None):
    args=['ss','-H','-ltnp']
    if port:args+=['sport = :'+str(port)]
    return checked(*args)
def owner_kind(s):
    if not s.strip():return 'none'
    pids=set(re.findall(r'pid=(\d+)',s))
    if not pids:return 'unknown'
    names=[]
    for p in pids:
        try: names.append(Path('/proc',p,'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace'))
        except OSError:return 'unknown'
    if all('hg-imx219-native-viewer.py' in x for x in names):return 'viewer'
    if all(re.search(r'(^|[/\s])nginx(?=[:\s]|$)',x) for x in names):return 'nginx'
    return 'other'

def logs():
    say('=== CAMERA SERVICE / PORT / JOURNAL ===')
    say(listeners(8000))
    for u in CAM_UNITS+FACE_UNITS:
        say(u+' '+cmd('systemctl','show',u,'-p','ActiveState','-p','SubState','-p','NRestarts','-p','Result').stdout)
    say(cmd('journalctl','-b','-u',CAM_UNITS[0],'-u',CAM_UNITS[1],'-u',CAM_UNITS[2],'-n','65','--no-pager','-o','short-monotonic',timeout=15).stdout[-13000:])
def verified_camera_units():
    expected=['mipi_cam.launch.py','hobot_codec.launch.py','hg-imx219-native-viewer.py']
    for u,marker in zip(CAM_UNITS,expected):
        if marker not in checked('systemctl','show',u,'-p','ExecStart','--value'):return False
    return True

# Use the existing, verified health parser and known unit signatures above.
# This boot service has no dependency on camera units, so it can safely stop/start them.
def boot_camera():
    safe_storage()
    if active('hg-stereo.service') or Path('/opt/rbidepro-final/enable-stereo-explicitly').exists():raise RuntimeError('STEREO_NOT_ISOLATED')
    if not verified_camera_units():raise RuntimeError('UNKNOWN_MONO_CAMERA_UNITS')
    if camera_window(8):
        for u in FACE_UNITS: checked('systemctl','start',u,timeout=25)
        if camera_window(8):return 'PASS_ALREADY_HEALTHY'
    for u in reversed(FACE_UNITS):checked('systemctl','stop',u,timeout=25)
    for u in reversed(CAM_UNITS):checked('systemctl','stop',u,timeout=25)
    for _ in range(10):
        if owner_kind(listeners(8000))=='none':break
        time.sleep(1)
    else:raise RuntimeError('CAMERA_PORT_8000_NOT_FREE')
    time.sleep(8)
    for u,delay in zip(CAM_UNITS,(5,3,1)):
        checked('systemctl','reset-failed',u,timeout=10)
        checked('systemctl','start',u,timeout=35);time.sleep(delay)
    if not camera_window(40):raise RuntimeError('NO_LIVE_JPEG_AFTER_ORDERED_START')
    for u in FACE_UNITS:
        checked('systemctl','reset-failed',u,timeout=10)
        checked('systemctl','start',u,timeout=30)
    if not camera_window(12) or not all(active(u) for u in CAM_UNITS+FACE_UNITS):raise RuntimeError('CAMERA_OR_FACE_AFTER_START_FAILED')
    return 'PASS_ORDERED_BOOT_START'
if __name__=='__main__':
    try:
        result=boot_camera();say('BOOT_CAMERA_RESULT='+result)
    except Exception as e:
        say('BOOT_CAMERA_RESULT=REVIEW_REQUIRED '+str(e))
        try:logs()
        except Exception as e2:say('CAMERA_LOG_ERROR='+str(e2))
        sys.exit(10)
