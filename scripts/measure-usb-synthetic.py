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
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
mode = str(args.mode)
log = args.output / f'{mode}.log'
gpu_paths = sorted(Path('/sys/class/drm').glob('renderD*/device/gpu_busy_percent'))
gpu = {str(path): [] for path in gpu_paths}
frames = args.seconds * args.mode.fps
command = [sys.executable, '-m', 'segunda_tela.usb.h264', '--mode', mode,
           '--frames', str(frames), '--realtime']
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
    'mode': mode, 'nominal_seconds': args.seconds, 'frames_requested': frames, 'command': command, 'source': 'synthetic ball, realtime 60Hz, socketpair',
    'returncode': process.returncode, 'timed_out': timed_out, 'wall_seconds': round(elapsed, 3),
    'user_cpu_seconds': usage.ru_utime, 'system_cpu_seconds': usage.ru_stime,
    'cpu_percent_one_core': round(100 * (usage.ru_utime + usage.ru_stime) / elapsed, 2),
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
