#!/usr/bin/env python3
"""Read-only UART recorder: time Linux boot, MHI failure and restart sequences.
Never sends characters, reboot commands, reset requests or watchdog writes.
"""
import argparse, datetime, json, re, signal, time
from pathlib import Path
import serial

ROOT_DIR = Path(__file__).resolve().parent.parent
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--port',default='/dev/ttyUSB0')
ap.add_argument('--baud',type=int,default=115200)
ap.add_argument('--duration',type=float,default=600,help='seconds, 0 means until interrupted')
ap.add_argument('--output',default=str(ROOT_DIR / 'research' / 'live-repair-20261021' / 'reboot-timer'))
a=ap.parse_args()
out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
started=time.monotonic();running=True;boot=0;anchor=None;mhi=None;partial='';events=[]
def stop(*_):
    global running
    running=False
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
def emit(kind,line,uptime,wall):
    event={'event':kind,'boot':boot,'wall_utc':wall,'recording_seconds':round(time.monotonic()-started,3),'kernel_uptime':uptime,'line':line}
    if uptime is not None and mhi is not None:event['since_mhi_seconds']=round(uptime-mhi,6)
    events.append(event);ev.write(json.dumps(event,ensure_ascii=False)+'\n');ev.flush()
    (out/'summary.json').write_text(json.dumps({'elapsed_seconds':round(time.monotonic()-started,3),'events':events},indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(event,ensure_ascii=False),flush=True)
with serial.Serial(a.port,a.baud,timeout=.2,exclusive=True) as port,(out/'serial.raw').open('ab',buffering=0) as raw,(out/'chunks.jsonl').open('a',buffering=1) as chunks,(out/'events.jsonl').open('a',buffering=1) as ev:
    print(f'Read-only timer armed on {a.port}; duration={a.duration}s; output={out}',flush=True)
    while running and (not a.duration or time.monotonic()-started<a.duration):
        data=port.read(8192)
        if not data:continue
        wall=datetime.datetime.now(datetime.timezone.utc).isoformat()
        raw.write(data);text=data.decode('utf-8',errors='replace');chunks.write(json.dumps({'wall_utc':wall,'monotonic':time.monotonic(),'data':text},ensure_ascii=False)+'\n')
        partial+=text
        lines=re.split('[\r\n]+',partial);partial=lines.pop()[-65536:]
        for line in lines:
            if not line:continue
            match=re.search(r'\[\s*(\d+\.\d+)\]',line);up=float(match[1]) if match else None
            if 'Booting Linux on physical CPU' in line:
                boot+=1;anchor=time.monotonic();mhi=None;emit('linux_boot',line,up,wall)
            elif 'MHI PCI device found' in line:emit('mhi_probe',line,up,wall)
            elif 'Power on setup success' in line:
                mhi=up;emit('mhi_power_on',line,up,wall)
            elif 'procd: - init -' in line:emit('userspace_init',line,up,wall)
            elif 'Device died' in line:emit('mhi_device_died',line,up,wall)
            elif 'device recovery started' in line:emit('mhi_recovery',line,up,wall)
            elif re.search(r'mhi-pci-generic.*:\s+reset\s*$',line):emit('mhi_pci_reset',line,up,wall)
            elif 'PCI Link Intialized' in line:emit('bootloader',line,up,wall)
            elif any(x in line for x in ['reboot: Restarting','Kernel panic','XHCI timeout','BUG: failure']):emit('restart_or_fault',line,up,wall)
    emit('recorder_stopped','No command sent to device.',None,datetime.datetime.now(datetime.timezone.utc).isoformat())
