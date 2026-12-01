#!/usr/bin/python3
"""Bounded local encode test: socketpair only, no EVDI, display, tablet or TCP port."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from segunda_tela.usb.video_mode import parse_mode

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--mode', type=parse_mode, required=True)
parser.add_argument('--seconds', type=int, default=30, choices=range(1, 61))
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--pattern', choices=('ball', 'solid-color'), default='ball')
parser.add_argument('--memory', choices=('host', 'system', 'va'), default='host')
queue_flags = parser.add_mutually_exclusive_group()
queue_flags.add_argument('--queue', action='store_true', help='force bounded synthetic queue')
queue_flags.add_argument('--serial', action='store_true', help='remove synthetic queue for before/after comparison')
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
mode = str(args.mode)
log = args.output / f'{mode}.log'
gpu_paths = sorted(Path('/sys/class/drm').glob('renderD*/device/gpu_busy_percent'))
gpu = {str(path): [] for path in gpu_paths}
frames = args.seconds * args.mode.fps
command = [sys.executable, '-m', 'segunda_tela.usb.h264', '--mode', mode,
           '--frames', str(frames), '--realtime']
# Fixed benchmark-only bootstrap; product CLI and source defaults stay unchanged.
if args.pattern != 'ball' or args.memory != 'host' or args.queue or args.serial:
    bootstrap = r"""
import sys
from segunda_tela.usb import h264
import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst
Gst.init(None)
mode, frames, pattern, memory, decouple = sys.argv[1:]
original = h264.pipeline_description
def description(*args, **kwargs):
    result = original(*args, **kwargs).replace('pattern=ball', 'pattern=' + pattern)
    boundary = 'queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 ! '
    if decouple == 'off':
        result = result.replace(boundary, '')
    elif decouple == 'on' and boundary not in result:
        result = result.replace('vapostproc', boundary + 'vapostproc')
    if memory == 'va':
        result = result.replace('video/x-raw,format=NV12', 'video/x-raw(memory:VAMemory),format=NV12')
    elif memory == 'system':
        result = result.replace('video/x-raw(memory:VAMemory),format=NV12', 'video/x-raw,format=NV12')
    return result
h264.pipeline_description = description
parse = Gst.parse_launch
def parse_launch(description):
    print('BENCH_PIPELINE ' + description, flush=True)
    pipeline = parse(description)
    def caps_probe(pad, info):
        event = info.get_event()
        if event is not None and event.type == Gst.EventType.CAPS:
            print('BENCH_CAPS ' + pad.get_parent_element().get_name() + ':' + pad.get_name()
                  + ' ' + event.parse_caps().to_string(), flush=True)
        return Gst.PadProbeReturn.OK
    for name in ('vapostproc0', 'vah264enc0'):
        element = pipeline.get_by_name(name)
        if element is None:
            raise RuntimeError('benchmark element missing: ' + name)
        for pad_name in ('sink', 'src'):
            pad = element.get_static_pad(pad_name)
            pad.add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM, caps_probe)
    return pipeline
Gst.parse_launch = parse_launch
sys.argv = ['usb-h264', '--mode', mode, '--frames', frames, '--realtime']
raise SystemExit(h264.main())
"""
    command = [sys.executable, '-c', bootstrap, mode, str(frames), args.pattern, args.memory, 'off' if args.serial else 'on' if args.queue else 'host']
usage_before = resource.getrusage(resource.RUSAGE_CHILDREN)
started = time.monotonic()
with log.open('w') as handle:
    process = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT,
                               env=dict(os.environ, PYTHONPATH=str(ROOT / 'src')))
    timed_out = False
    try:
        while process.poll() is None:
            if time.monotonic() - started > max(args.seconds * 4, 30):
                timed_out = True
                process.kill()
                break
            for path in gpu:
                try:
                    gpu[path].append(int(Path(path).read_text().strip()))
                except (OSError, ValueError):
                    pass
            time.sleep(0.5)
        process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
elapsed = time.monotonic() - started
usage = resource.getrusage(resource.RUSAGE_CHILDREN)
text = log.read_text()
summary = re.search(r'host AUs=(\d+) duração=([\d.]+)s fps=([\d.]+)', text)
result = {
    'mode': mode, 'nominal_seconds': args.seconds, 'frames_requested': frames, 'command': command, 'source': f'synthetic {args.pattern}, realtime 60Hz, socketpair',
    'pattern': args.pattern, 'memory': args.memory, 'queue': 'off' if args.serial else 'on' if args.queue else 'host',
    'returncode': process.returncode, 'timed_out': timed_out, 'wall_seconds': round(elapsed, 3),
    'cpu_accounting_before': [usage_before.ru_utime, usage_before.ru_stime],
    'user_cpu_seconds': usage.ru_utime - usage_before.ru_utime,
    'system_cpu_seconds': usage.ru_stime - usage_before.ru_stime,
    'cpu_percent_one_core': round(100 * (usage.ru_utime + usage.ru_stime - usage_before.ru_utime - usage_before.ru_stime) / elapsed, 2),
    'peak_rss_kib': usage.ru_maxrss,
    'host_summary': {'aus': int(summary[1]), 'seconds': float(summary[2]), 'fps': float(summary[3])} if summary else None,
    'five_second_fps': [float(v) for v in re.findall(r'janela AUs=([\d.]+)/s', text)],
    'gpu_global_busy_percent': {p: {'samples': len(values), 'mean': round(statistics.mean(values), 2),
                                  'max': max(values)} for p, values in gpu.items() if values},
    'limitations': 'GPU busy is shared device-wide (includes other workloads), not encoder-only. Synthetic encode cadence is not desktop capture, USB throughput or Android presentation. No live session resources changed.',
}
(args.output / f'{mode}.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
raise SystemExit(1 if timed_out else process.returncode)
