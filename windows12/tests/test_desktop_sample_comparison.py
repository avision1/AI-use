"""Compare captured idle samples without measuring the test host."""

import copy
import io
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/compare-desktop-samples.py'
COMPARATOR = runpy.run_path(str(SCRIPT))


def report(interval=5):
    samples = []
    for index in range(1, 4):
        row = {'avg10': 0, 'avg60': 0, 'avg300': 0, 'total_us': 600_000 + 20_000 * index}
        samples.append({
            'interval_number': index,
            'elapsed_seconds': interval * index,
            'interval_seconds': interval,
            'cpu_idle_percent': 95 + index,
            'memory': {'total_bytes': 4096, 'available_bytes': 1024 + index * 256,
                       'swap_used_bytes': 512 - index * 128, 'swap_total_bytes': 2048},
            'root_filesystem': {'total_bytes': 32768, 'used_bytes': 8192},
            'pressure': {'cpu': {'some': row, 'full': None},
                         'memory': {'some': row, 'full': row.copy()}, 'io': None},
        })
    return {
        'schema_version': 1,
        'started_at_utc': '2026-11-30T04:42:37.206451+00:00',
        'requested_intervals': len(samples),
        'requested_interval_seconds': interval,
        'environment': {'architecture': 'x86_64', 'logical_cpus': 2, 'session_type': 'wayland',
                        'kernel_release': '6.12.118+deb13-amd64', 'root_filesystem_type': 'ext4'},
        'samples': samples,
    }


class DesktopSampleComparisonTests(unittest.TestCase):
    def compare(self, baseline, candidate):
        return COMPARATOR['compare'](COMPARATOR['inspect_report'](baseline),
                                     COMPARATOR['inspect_report'](candidate))

    def test_summaries_and_deltas_use_within_run_measurements(self):
        baseline = report()
        candidate = copy.deepcopy(baseline)
        for index, sample in enumerate(candidate['samples'], 1):
            sample['memory']['available_bytes'] += 128
            sample['cpu_idle_percent'] -= 1
            sample['root_filesystem']['used_bytes'] -= 1024
            sample['memory']['swap_used_bytes'] = index * 128
            sample['pressure']['cpu']['some']['total_us'] = 4_000_000 + 30_000 * index
        result = self.compare(baseline, candidate)
        self.assertTrue(result['recorded_profile_matches'])
        self.assertIn('Repeated trials', result['scope'])
        self.assertEqual(result['baseline']['metrics']['mem_available_bytes'],
                         {'median': 1536, 'min': 1280, 'max': 1792, 'count': 3})
        self.assertEqual(result['baseline']['psi_window_seconds'], 10)
        self.assertEqual(result['baseline']['pressure']['cpu_some']['stall_us'], 40_000)
        deltas = result['candidate_minus_baseline']
        self.assertEqual(deltas['metric_medians']['mem_available_bytes'], 128)
        self.assertEqual(deltas['metric_medians']['cpu_idle_percent'], -1)
        self.assertEqual(deltas['metric_medians']['root_used_bytes'], -1024)
        self.assertEqual(deltas['swap_used_change_bytes'], 512)
        self.assertAlmostEqual(deltas['psi_stall_percentage_points']['cpu_some'], 0.2)
        self.assertIsNone(deltas['psi_stall_percentage_points']['io_some'])

    def test_different_and_unknown_controls_are_visible(self):
        candidate = report(interval=4)
        candidate['environment'].update(kernel_release='other', session_type=None)
        candidate['samples'][0]['memory']['total_bytes'] = 8192
        candidate['samples'][1]['cpu_idle_percent'] = None
        result = self.compare(report(), candidate)
        self.assertFalse(result['recorded_profile_matches'])
        fields = result['profile_comparison']
        self.assertEqual(fields['logical_cpus']['status'], 'match')
        self.assertEqual(fields['session_type']['status'], 'unknown')
        self.assertEqual(fields['kernel_release']['status'], 'different')
        self.assertEqual(fields['requested_interval_seconds']['status'], 'different')
        self.assertEqual(fields['mem_total_bytes']['candidate'], [4096, 8192])
        self.assertEqual(result['candidate']['metrics']['cpu_idle_percent']['count'], 2)

    def test_psi_resets_and_single_sample_have_no_reported_stall(self):
        candidate = report()
        candidate['samples'][1]['pressure']['cpu']['some']['total_us'] = 1
        baseline = report()
        baseline['samples'] = baseline['samples'][:1]
        baseline['requested_intervals'] = 1
        result = self.compare(baseline, candidate)
        self.assertIsNone(result['baseline']['pressure']['cpu_some']['stall_percent'])
        self.assertIsNone(result['candidate']['pressure']['cpu_some']['stall_us'])
        self.assertIsNone(result['candidate_minus_baseline']['psi_stall_percentage_points']['cpu_some'])

    def test_cli_rejects_truncated_reports_with_input_path(self):
        baseline = report()
        baseline['samples'].pop()
        arguments = [str(SCRIPT), 'baseline.json', 'candidate.json']
        with patch.object(sys, 'argv', arguments), patch.object(sys, 'stderr', io.StringIO()) as stderr, \
                patch.object(Path, 'read_text', return_value=json.dumps(baseline)), \
                self.assertRaises(SystemExit) as raised:
            COMPARATOR['main']()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn('baseline.json: Invalid sample schedule', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
