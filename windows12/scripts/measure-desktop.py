#!/usr/bin/env python3
"""Sample Linux guest resources without privileges or settings changes."""

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import time


PROC = Path('/proc')
MEMORY_FIELDS = {
    'MemTotal': 'total_bytes',
    'MemAvailable': 'available_bytes',
    'SwapTotal': 'swap_total_bytes',
    'SwapFree': 'swap_free_bytes',
}


def optional_text(path):
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return None


def kibibytes(fields, label):
    if len(fields) != 2 or fields[1] != 'kB' or not fields[0].isdecimal():
        raise ValueError(f'Invalid {label} counter')
    return int(fields[0]) * 1024


def parse_memory(text):
    counters = dict.fromkeys(MEMORY_FIELDS.values())
    for line in text.splitlines():
        name, _, value = line.partition(':')
        if name not in MEMORY_FIELDS:
            continue
        key = MEMORY_FIELDS[name]
        if counters[key] is not None:
            raise ValueError(f'Duplicate /proc/meminfo field: {name}')
        counters[key] = kibibytes(value.split(), f'/proc/meminfo {name}')
    total = counters['total_bytes']
    available = counters['available_bytes']
    swap_total = counters['swap_total_bytes']
    swap_free = counters['swap_free_bytes']
    if not total or (available is not None and available > total):
        raise ValueError('Invalid /proc/meminfo memory totals')
    counters['swap_used_bytes'] = None
    if swap_total is not None and swap_free is not None:
        if swap_free > swap_total:
            raise ValueError('Invalid /proc/meminfo swap totals')
        counters['swap_used_bytes'] = swap_total - swap_free
    return counters


def cpu_counters():
    with (PROC / 'stat').open(encoding='ascii') as stream:
        fields = stream.readline().split()
    # Guest and guest_nice are already included in user and nice.
    if len(fields) < 5 or fields[0] != 'cpu' or not all(n.isdecimal() for n in fields[1:9]):
        raise ValueError('Invalid aggregate CPU counters in /proc/stat')
    return tuple(int(n) for n in fields[1:9])


def cpu_idle_percent(before, after):
    if len(before) != len(after):
        return None
    delta = [end - start for start, end in zip(before, after)]
    total = sum(delta)
    # A counter can move backwards, notably iowait. Such an interval is unusable.
    if not total or min(delta) < 0:
        return None
    return 100 * delta[3] / total


def parse_pressure(text, source):
    if text is None:
        return None
    measurements = {'some': None, 'full': None}
    for line in text.splitlines():
        kind, _, value = line.partition(' ')
        if kind not in measurements:
            continue
        if measurements[kind] is not None:
            raise ValueError(f'Duplicate {kind} pressure row in {source}')
        fields = value.split()
        try:
            values = dict(item.split('=', 1) for item in fields)
            averages = {key: float(values[key]) for key in ('avg10', 'avg60', 'avg300')}
            total = int(values['total'])
        except (KeyError, ValueError) as error:
            raise ValueError(f'Invalid pressure fields in {source}') from error
        if len(values) != len(fields):
            raise ValueError(f'Duplicate pressure field in {source}')
        if not all(0 <= value <= 100 for value in averages.values()) or total < 0:
            raise ValueError(f'Invalid pressure values in {source}')
        measurements[kind] = {**averages, 'total_us': total}
    return measurements if measurements['some'] is not None else None


def filesystem_type():
    text = optional_text(PROC / 'self/mountinfo')
    for line in (text or '').splitlines():
        left, _, right = line.partition(' - ')
        fields = left.split()
        if len(fields) > 4 and fields[4] == '/' and right:
            return right.split()[0]
    return None


def system_identity():
    os_release = getattr(platform, 'freedesktop_os_release', None)
    try:
        release = os_release() if os_release else {}
    except OSError:
        release = {}
    uname = os.uname()
    return {
        'distribution_id': release.get('ID'),
        'distribution_version': release.get('VERSION_ID'),
        'distribution_name': release.get('PRETTY_NAME'),
        'architecture': uname.machine,
        'kernel_release': uname.release,
        'logical_cpus': os.cpu_count(),
        'session_type': os.environ.get('XDG_SESSION_TYPE') or None,
        'boot_id': optional_text(PROC / 'sys/kernel/random/boot_id') or None,
        'root_filesystem_type': filesystem_type(),
    }


def sample_resources():
    stat = os.statvfs('/')
    block = stat.f_frsize or stat.f_bsize
    pressure = {}
    for name in ('cpu', 'memory', 'io'):
        path = PROC / 'pressure' / name
        pressure[name] = parse_pressure(optional_text(path), path)
    return {
        'memory': parse_memory((PROC / 'meminfo').read_text(encoding='ascii')),
        'root_filesystem': {
            'total_bytes': stat.f_blocks * block,
            'used_bytes': (stat.f_blocks - stat.f_bfree) * block,
            'available_bytes': stat.f_bavail * block,
        },
        'pressure': pressure,
    }


def read_process_file(fd, name):
    with os.fdopen(os.open(name, os.O_RDONLY, dir_fd=fd), encoding='utf-8',
                   errors='replace') as stream:
        return stream.read().strip()


def process_pss():
    processes = []
    unreadable = 0
    for path in PROC.iterdir():
        if not path.name.isdecimal():
            continue
        try:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            continue
        try:
            if os.fstat(fd).st_uid != os.geteuid():
                continue
            name = read_process_file(fd, 'comm')
            rollup = read_process_file(fd, 'smaps_rollup')
            pss = next((line.split()[1:] for line in rollup.splitlines()
                        if line.startswith('Pss:')), None)
            if pss is None:
                unreadable += 1
                continue
            processes.append({'pid': int(path.name), 'name': name,
                              'pss_bytes': kibibytes(pss, f'PID {path.name} PSS')})
        except (OSError, ValueError):
            unreadable += 1
        finally:
            os.close(fd)
    return {
        'effective_uid': os.geteuid(),
        'unreadable_same_uid': unreadable,
        'processes': sorted(processes, key=lambda row: (-row['pss_bytes'], row['pid'])),
    }


def measure(intervals, seconds, include_pss=False):
    identity = system_identity()
    started = datetime.now(timezone.utc).isoformat()
    previous = cpu_counters()
    start = last = time.monotonic()
    samples = []
    for number in range(1, intervals + 1):
        remaining = last + seconds - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        current = cpu_counters()
        now = time.monotonic()
        samples.append({
            'interval_number': number,
            'elapsed_seconds': now - start,
            'interval_seconds': now - last,
            'cpu_idle_percent': cpu_idle_percent(previous, current),
            **sample_resources(),
        })
        previous, last = current, now
    report = {
        'schema_version': 1,
        'started_at_utc': started,
        'requested_interval_seconds': seconds,
        'requested_intervals': intervals,
        'environment': identity,
        'samples': samples,
    }
    if include_pss:
        report['process_pss_after_sampling'] = process_pss()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intervals', type=int, default=12,
                        help='Number of completed intervals (default: 12)')
    parser.add_argument('--interval', type=float, default=5,
                        help='Seconds per interval (default: 5)')
    parser.add_argument('--pss', action='store_true',
                        help='After sampling, report readable PSS for processes owned by this UID')
    args = parser.parse_args()
    if args.intervals < 1:
        parser.error('--intervals must be at least 1')
    if not math.isfinite(args.interval) or args.interval <= 0:
        parser.error('--interval must be a finite number greater than 0')
    try:
        report = measure(args.intervals, args.interval, args.pss)
    except (OSError, OverflowError, ValueError) as error:
        parser.exit(1, f'{parser.prog}: measurement failed: {error}\n')
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
