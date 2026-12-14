#!/usr/bin/env python3
"""RDK CAN startup settle, at most one warning-only link cycle per boot.
No CAN application TX, firmware changes, or automatic BUS-OFF recovery.
"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
MARKER=Path('/run/rbidepro-final-can-init-v4.used')
MIN_BOOT_UPTIME=45
SETTLE_SECONDS=60
STABLE_SECONDS=8
CAPTURE_SECONDS=15

def say(s):print(s,flush=True)
def run(*args,timeout=8):
    p=subprocess.run(args,capture_output=True,text=True,timeout=timeout,env={**os.environ,'LC_ALL':'C'})
    if p.returncode:raise RuntimeError('COMMAND_FAILED '+str(args)+' '+p.stderr[-500:])
    return p.stdout

def snap():return run('ip','-details','-statistics','link','show','dev','can0')
def state(s):
    m=re.search(r'\bcan state ([A-Z-]+)',s);return m[1] if m else 'UNKNOWN'
def berr(s):
    m=re.search(r'\bberr-counter tx (\d+) rx (\d+)\)',s)
    if not m:raise RuntimeError('CAN_ERROR_COUNTER_MISSING')
    return int(m[1]),int(m[2])
def configured(s):return bool(re.search(r'<[^>]*\bUP\b[^>]*>',s) and re.search(r'\bbitrate\s+500000\b',s) and re.search(r'\brestart-ms\s+0\b',s))
def timing(s):
    v=[]
    for k in ('bitrate','sample-point','tq','prop-seg','phase-seg1','phase-seg2','sjw','restart-ms'):
        m=re.search(r'\b'+k+r'\s+(\S+)',s)
        if not m:raise RuntimeError('CAN_TIMING_MISSING '+k)
        v.append(m[1])
    return tuple(v)
def counters(s):
    lines=s.splitlines()
    for i,l in enumerate(lines[:-1]):
        if 're-started' in l and 'bus-off' in l:
            v=lines[i+1].split()[:6]
            if len(v)==6 and all(x.isdigit() for x in v):return tuple(map(int,v))
    raise RuntimeError('CAN_COUNTERS_MISSING')
def stats():return tuple(int((Path('/sys/class/net/can0/statistics')/x).read_text()) for x in ('rx_packets','tx_packets','rx_dropped','tx_dropped','rx_errors','tx_errors'))
def agent_stopped():
    s=run('systemctl','show','hg-agent.service','-p','ActiveState','--value').strip()
    if s not in ('inactive','failed'):raise RuntimeError('AGENT_NOT_STOPPED '+s)

def guarded_sample(expected=None):
    agent_stopped();s=snap();n=stats();e=counters(s);b=berr(s)
    if not configured(s) or (expected is not None and timing(s)!=expected):raise RuntimeError('UNEXPECTED_CAN_CONFIGURATION')
    # Never reset a genuine bus-off/passive controller, or one that has sent
    # application frames in this boot. Receive-only transient errors may settle.
    if state(s) not in ('ERROR-ACTIVE','ERROR-WARNING') or e[0] or e[4] or e[5] or b[0] or n[1] or n[3] or n[5]:
        say(s);raise RuntimeError('CAN_BOOT_REFUSED_REAL_ERROR_OR_TX_HISTORY')
    return s,n,e,b

def settle():
    start=time.monotonic();good_since=None;previous=None
    first=guarded_sample();expected=timing(first[0]);say(first[0])
    for i in range(SETTLE_SECONDS+1):
        cur=guarded_sample(expected);s,n,e,b=cur;now=time.monotonic()
        if previous is not None and (any(x<y for x,y in zip(e,previous[2])) or n[0]<previous[1][0]):raise RuntimeError('CAN_COUNTERS_RESET_WHILE_SETTLING')
        # RX drops while no capture socket is open are reported separately;
        # strict drop/error deltas are enforced inside the live capture.
        steady=previous is not None and e==previous[2] and n[4]==previous[1][4]
        if b==(0,0) and steady:
            if good_since is None:good_since=now
        else:good_since=None
        if i%5==0 or (previous is not None and b!=previous[3]):
            say('CAN_SETTLE seconds=%d state=%s tx=%d rx=%d stable=%d'%(int(now-start),state(s),*b,0 if good_since is None else int(now-good_since)))
        if good_since is not None and now-good_since>=STABLE_SECONDS:
            say('CAN_SETTLE_ZERO_STABLE=PASS');return cur,expected
        if now-start>=SETTLE_SECONDS:break
        previous=cur;time.sleep(1)
    raise RuntimeError('CAN_SETTLE_TIMEOUT_NO_CONTINUOUS_ZERO_ERROR_WINDOW')

def parse_capture(raw):
    masks={};diag=0;times=[];error=0
    for l in raw.splitlines():
        m=re.search(r'\((\d+\.\d+)\)\s+can0\s+130#[0-9A-Fa-f]{12}([0-9A-Fa-f]{2})[0-9A-Fa-f]{2}\b',l)
        if m:masks[m[2].upper()]=masks.get(m[2].upper(),0)+1;times.append(float(m[1]))
        if re.search(r'\b131#[0-9A-Fa-f]{16}\b',l):diag+=1
        if re.search(r'\b2[0-9A-Fa-f]{7}#',l):error+=1
    gaps=[b-a for a,b in zip(times,times[1:])]
    return masks,diag,error,max(gaps,default=999),all(0<=g<2 for g in gaps)

def check_sample(cur,base,require_active=False):
    s,n,e,b=cur
    if b!=(0,0) or e!=base[2] or n[4:]!=base[1][4:] or n[0]<base[1][0] or (require_active and state(s)!='ERROR-ACTIVE'):
        say(s);raise RuntimeError('CAN_ERROR_OR_STATE_CHANGED_DURING_CAPTURE')

def observe(label,expected,require_active=False):
    base=guarded_sample(expected);check_sample(base,base,require_active)
    with tempfile.TemporaryFile(mode='w+b',dir='/run') as out,tempfile.TemporaryFile(mode='w+b',dir='/run') as err:
        p=subprocess.Popen(['timeout','-k','2s','-s','INT',str(CAPTURE_SECONDS)+'s','candump','-L','-D','can0,0:0,#1FFFFFFF'],stdout=out,stderr=err,env={**os.environ,'LC_ALL':'C'},start_new_session=True)
        in_window=None;last=None;start=time.monotonic()
        try:
            time.sleep(0.5)
            while p.poll() is None:
                if time.monotonic()-start>CAPTURE_SECONDS+4:raise RuntimeError('CAN_CAPTURE_TIMEOUT')
                cur=guarded_sample(expected);check_sample(cur,base,require_active)
                if p.poll() is not None:break
                if in_window is None:in_window=cur
                else:
                    if cur[1][2]!=in_window[1][2]:raise RuntimeError('CAN_RX_DROP_DURING_LIVE_CAPTURE')
                    if cur[1][0]<last[1][0]:raise RuntimeError('CAN_RX_COUNTER_REGRESSION')
                last=cur
                time.sleep(0.8)
            rc=p.wait(timeout=3)
        finally:
            if p.poll() is None:
                import signal
                try:os.killpg(p.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try:os.killpg(p.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                    p.wait()
        out.seek(0);raw=out.read(1024*1024).decode(errors='replace');err.seek(0);stderr=err.read(4096).decode(errors='replace')
    final=guarded_sample(expected);check_sample(final,base,require_active)
    masks,diag,errors,gap,gaps_ok=parse_capture(raw)
    say(label+'_RAW_MASKS='+json.dumps(masks));say(label+'_DIAG_FRAMES='+str(diag));say(label+'_ERROR_FRAMES='+str(errors));say(label+'_MAX_FRAME_GAP='+str(gap));say(label+'_CAPTURE_STDERR='+stderr.strip());say(label+'_COUNTER_DELTA='+str(tuple(b-a for a,b in zip(base[1],final[1]))))
    if rc!=124 or stderr.strip() or in_window is None or last is None or last[1][0]<=in_window[1][0] or sum(masks.values())<60 or diag<5 or errors or not gaps_ok or gap>=2 or final[1][0]<=base[1][0]:raise RuntimeError(label+'_OBSERVATION_FAILED')
    say(label+'=PASS');return final

def main():
    if os.geteuid()!=0:raise RuntimeError('ROOT_REQUIRED')
    # The failing log showed RX=48 at boot+18s. Do not assess the bus
    # until the early hardware bring-up has elapsed. Monotonic uptime only.
    uptime=float(Path('/proc/uptime').read_text().split()[0])
    delay=max(0,MIN_BOOT_UPTIME-uptime)
    if delay:
        say('CAN_BOOT_DELAY_SECONDS='+str(round(delay,1)));time.sleep(delay)
    candidate,expected=settle()
    observed=observe('CAN_BOOT_PRECHECK',expected)
    check_sample(observed,candidate)
    now=guarded_sample(expected);check_sample(now,observed)
    if state(now[0])=='ERROR-WARNING':
        fd=os.open(str(MARKER),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
        # Last guard before the sole authorized link initialization.
        latest=guarded_sample(expected);check_sample(latest,now)
        if state(latest[0])=='ERROR-WARNING':
            say('CAN_BOOT_INIT=ONE_SETTLED_WARNING_LINK_CYCLE')
            run('ip','link','set','dev','can0','down');run('ip','link','set','dev','can0','up');time.sleep(2)
        else:say('CAN_BOOT_INIT=NOT_NEEDED_STATE_RECOVERED')
        check_sample(guarded_sample(expected),latest,True)
        observe('CAN_BOOT_POSTCHECK',expected,True)
    elif state(now[0])=='ERROR-ACTIVE':
        say('CAN_BOOT_INIT=NOT_NEEDED');check_sample(now,observed,True)
    else:raise RuntimeError('CAN_BOOT_UNEXPECTED_STATE')
    say(snap());say('CAN_BOOT_COMMUNICATION=PASS')
if __name__=='__main__':
    try:main()
    except Exception as e:say('FAILED='+str(e));sys.exit(2)
