#!/usr/bin/env python3
"""Compare two existing measure-desktop.py idle reports as a single pilot."""

import argparse
import json
import math
from pathlib import Path
from statistics import median


PROFILE_FIELDS = ('architecture', 'logical_cpus', 'session_type', 'kernel_release',
                  'root_filesystem_type')
PRESSURE_ROWS = {'cpu': ('some',), 'memory': ('some', 'full'), 'io': ('some', 'full')}
PILOT_SCOPE = (
    'Each input describes one sampler run. The intervals measure within-run variation. '
    'Repeated trials, cohort performance and UX are untested by this comparison. '
    'Confirm VM configuration, login timing, network state and workload separately.'
)


def number(value, label, *, minimum=0, maximum=None):
    if (type(value) not in (int, float) or not math.isfinite(value) or value < minimum
            or (maximum is not None and value > maximum)):
        raise ValueError(f'Invalid {label}: {value!r}')
    return value


def summarize(values):
    available = [value for value in values if value is not None]
    if not available:
        return None
    return {'count': len(available), 'median': median(available),
            'min': min(available), 'max': max(available)}


def delta(before, after):
    if before is None or after is None:
        return None
    return after - before


def pressure_stats(samples, resource, kind, duration):
    totals = []
    for sample in samples:
        rows = sample['pressure'][resource]
        row = rows[kind] if rows is not None else None
        totals.append(number(row['total_us'], 'PSI total_us') if row is not None else None)
    # The first counter snapshot has no matching pre-sample value in the report.
    if (duration <= 0 or None in totals
            or any(after < before for before, after in zip(totals, totals[1:]))):
        return {'stall_us': None, 'stall_percent': None}
    growth = totals[-1] - totals[0]
    return {'stall_us': growth, 'stall_percent': growth / (duration * 10_000)}


def inspect_report(report):
    if type(report['schema_version']) is not int or report['schema_version'] != 1:
        raise ValueError('Expected sampler schema_version 1')
    count = report['requested_intervals']
    interval = number(report['requested_interval_seconds'], 'requested interval seconds')
    samples = report['samples']
    if (type(count) is not int or count < 1 or not isinstance(samples, list)
            or len(samples) != count or interval <= 0):
        raise ValueError('Invalid sample schedule')
    env = report['environment']
    if not isinstance(env, dict):
        raise ValueError('Invalid environment metadata')

    elapsed = []
    observed_intervals = []
    memory_total = set()
    metrics = {key: [] for key in ('mem_available_bytes', 'cpu_idle_percent', 'swap_total_bytes',
                                  'swap_used_bytes', 'root_used_bytes')}
    for index, sample in enumerate(samples, 1):
        timestamp = number(sample['elapsed_seconds'], 'sample elapsed seconds')
        sample_interval = number(sample['interval_seconds'], 'actual interval seconds')
        if (sample['interval_number'] != index or timestamp <= (elapsed[-1] if elapsed else 0)
                or sample_interval <= 0):
            raise ValueError('Invalid completed sample order or timing')
        elapsed.append(timestamp)
        observed_intervals.append(sample_interval)
        memory = sample['memory']
        total = number(memory['total_bytes'], 'MemTotal bytes', minimum=1)
        memory_total.add(total)
        values = {'mem_available_bytes': (memory['available_bytes'], total),
                  'cpu_idle_percent': (sample['cpu_idle_percent'], 100),
                  'swap_total_bytes': (memory['swap_total_bytes'], None),
                  'swap_used_bytes': (memory['swap_used_bytes'], memory['swap_total_bytes']),
                  'root_used_bytes': (sample['root_filesystem']['used_bytes'],
                                      sample['root_filesystem']['total_bytes'])}
        for key, (value, maximum) in values.items():
            metrics[key].append(number(value, key, maximum=maximum) if value is not None else None)

    profile = {key: env.get(key) for key in PROFILE_FIELDS}
    profile.update(requested_intervals=count, requested_interval_seconds=interval,
                   mem_total_bytes=sorted(memory_total))
    duration = elapsed[-1] - elapsed[0]
    return {
        'started_at_utc': report['started_at_utc'],
        'environment': env,
        'profile': profile,
        'elapsed_seconds': elapsed[-1],
        'observed_interval_seconds': summarize(observed_intervals),
        'psi_window_seconds': duration,
        'metrics': {key: summarize(values) for key, values in metrics.items()},
        'swap_used_change_bytes': delta(metrics['swap_used_bytes'][0], metrics['swap_used_bytes'][-1]),
        'pressure': {
            f'{resource}_{kind}': pressure_stats(samples, resource, kind, duration)
            for resource, kinds in PRESSURE_ROWS.items() for kind in kinds
        },
    }


def compare(baseline, candidate):
    profile = {}
    for key, before in baseline['profile'].items():
        after = candidate['profile'][key]
        status = 'unknown'
        if before is not None and after is not None:
            status = 'match' if before == after else 'different'
        profile[key] = {'baseline': before, 'candidate': after, 'status': status}
    # PSI reports cumulative microseconds. Normalize by the observed window for the delta.
    return {
        'scope': PILOT_SCOPE,
        'profile_comparison': profile,
        'recorded_profile_matches': all(field['status'] == 'match' for field in profile.values()),
        'baseline': baseline,
        'candidate': candidate,
        'candidate_minus_baseline': {
            'metric_medians': {
                key: delta(before['median'], candidate['metrics'][key]['median'])
                if before is not None and candidate['metrics'][key] is not None else None
                for key, before in baseline['metrics'].items()
            },
            'swap_used_change_bytes': delta(baseline['swap_used_change_bytes'],
                                            candidate['swap_used_change_bytes']),
            'psi_stall_percentage_points': {
                key: delta(before['stall_percent'], candidate['pressure'][key]['stall_percent'])
                for key, before in baseline['pressure'].items()
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, help='Baseline sampler JSON report')
    parser.add_argument('candidate', type=Path, help='Candidate sampler JSON report')
    args = parser.parse_args()
    reports = []
    for path in (args.baseline, args.candidate):
        try:
            report = inspect_report(json.loads(path.read_text(encoding='utf-8')))
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
            parser.exit(1, f'{parser.prog}: {path}: {error}\n')
        reports.append({'source': str(path), **report})
    print(json.dumps(compare(*reports), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
