#!/usr/bin/env python3
"""Read-only factory Ethernet inventory, bound to RDK eth0 only.

No credentials, no controller reconfiguration, no CAN/motor endpoints.
Installed on each prepared TF card. Windows can retrieve wlan0 IPv4
via its direct Ethernet cable without needing SSH or Python.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import urllib.request

PORT=18991
EXPECTED_ETH0='192.168.127.10'
ENV=Path('/home/sunrise/hg-robot/rdk_agent/.env')


def out(*args, timeout=3):
    try:
        s=subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=timeout)
        return s.stdout.strip() if s.returncode == 0 else ''
    except Exception:
        return ''


def env_value(key):
    if not ENV.is_file():
        return ''
    for line in ENV.read_text(encoding='utf-8-sig',errors='replace').splitlines():
        if re.match(r'^\s*'+re.escape(key)+r'\s*=',line):
            return line.partition('=')[2].strip().strip('"\'')
    return ''


def ip_of(nic):
    result=out('ip','-4','-o','addr','show','dev',nic)
    match=re.search(r'\binet\s+(\d+\.\d+\.\d+\.\d+)/',result)
    return match.group(1) if match else ''


def mac_of(nic):
    try:
        return (Path('/sys/class/net')/nic/'address').read_text().strip()
    except OSError:
        return ''


def get_data():
    camera={}
    try:
        req=urllib.request.Request('http://127.0.0.1:8000/health')
        with urllib.request.urlopen(req,timeout=1.5) as f:
            payload=json.loads(f.read(32768))
            camera={k:payload.get(k) for k in ('ok','camera','pipeline','video_fps')}
    except Exception:
        pass
    public=Path('/etc/ssh/ssh_host_ed25519_key.pub')
    model=Path('/proc/device-tree/model')
    return {
        'protocol':'RBIDEPRO_LAB_ETH_INVENTORY_V1',
        'robot_id':env_value('ROBOT_ID'),
        'hostname':out('hostname'),
        'eth0_ipv4':ip_of('eth0'),
        'wlan0_ipv4':ip_of('wlan0'),
        'wlan0_mac':mac_of('wlan0'),
        'eth0_mac':mac_of('eth0'),
        'ssid':out('iwgetid','-r'),
        'agent':out('systemctl','is-active','hg-agent.service'),
        'camera':camera,
        'ssh_ed25519_public_key':public.read_text().strip() if public.is_file() else '',
        'ssh_ed25519_pub':out('ssh-keygen','-lf',str(public)),
        'model':model.read_bytes().decode('utf-8','replace').replace('\x00','').strip() if model.is_file() else '',
    }


class Handler(BaseHTTPRequestHandler):
    server_version='RBIDEPRO-LAB-INVENTORY/1.0'
    def do_GET(self):
        # Refuse access from other Ethernet segments; service is also bound
        # to eth0 via SO_BINDTODEVICE, not exposed on WLAN or public networks.
        if not self.client_address[0].startswith('192.168.127.'):
            self.send_error(403)
            return
        if self.path not in ('/status','/health'):
            self.send_error(404)
            return
        data=get_data()
        if data['eth0_ipv4'] != EXPECTED_ETH0:
            self.send_error(503,'eth0 static address unexpected')
            return
        if not data['robot_id'] in ('robot_01','robot_02','robot_03','robot_04'):
            self.send_error(503,'robot ID missing')
            return
        if self.path == '/health':
            payload={'ok':True,'protocol':'RBIDEPRO_LAB_ETH_INVENTORY_V1','robot_id':data['robot_id']}
        else:
            payload=data
        raw=json.dumps(payload,ensure_ascii=True,separators=(',',':')).encode('ascii')
        self.send_response(200)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def log_message(self, fmt, *args):
        # Log only the direct Ethernet client; no passwords are stored.
        print('%s %s' % (self.client_address[0],fmt % args),flush=True)


class EthBoundServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def server_bind(self):
        # Force the service onto the physical eth0 interface, regardless of
        # other routes/addresses. Linux SO_BINDTODEVICE = 25.
        self.socket.setsockopt(socket.SOL_SOCKET, 25, b'eth0\x00')
        super().server_bind()


def main():
    if os.geteuid() != 0:
        raise RuntimeError('ROOT_REQUIRED_TO_BIND_ONLY_TO_ETH0')
    if ip_of('eth0') != EXPECTED_ETH0:
        raise RuntimeError('ETH0_MUST_BE_192_168_127_10_FOR_DIRECT_CABLE_TOOL')
    server=EthBoundServer((EXPECTED_ETH0,PORT),Handler)
    print('ETH_INVENTORY_READY=http://'+EXPECTED_ETH0+':'+str(PORT)+'/status',flush=True)
    server.serve_forever(poll_interval=0.5)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('ETH_INVENTORY_FAILED='+str(exc),file=sys.stderr,flush=True)
        sys.exit(2)
