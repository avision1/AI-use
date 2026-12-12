import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/retire-builder-disk.py'
retire = runpy.run_path(str(SCRIPT))['retire']


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def write_record(path, data):
    put(path, json.dumps(data).encode())


def qcow(path, backing=None):
    reference = os.fsencode(backing) if backing is not None else b''
    put(path, struct.pack('>4sIQI', b'QFI\xfb', 3, 104 if reference else 0, len(reference))
        + b'\0' * 84 + reference)


class RetireBuilderDiskTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temp).resolve()
        namespace = retire.__globals__
        self.enterContext(patch.dict(namespace, ROOT=root))
        self.enterContext(patch.dict(namespace['exclusive_runner'].__wrapped__.__globals__, ROOT=root))
        self.paths = namespace['RUNS']['paths'](root, 'finished')
        self.audit = root / 'artifacts/audit-finished/result.json'
        self.disk = self.paths['disk']
        self.receipt = self.disk.with_name('disk-retirement.jsonl')
        self.lock = self.paths['runner_lock']
        put(self.lock, b'')
        cloud = self.paths['base'] / 'debian-13-genericcloud-amd64-20261021-2638.qcow2'
        qcow(cloud)
        qcow(self.disk, cloud)
        source_hash = put(self.paths['checks'], b'frozen source')
        put(self.paths['source_lock'], source_hash.encode())
        output = self.paths['output']
        put(output / 'build.exit', b'0\n')
        self.iso = output / 'windows12-amd64-preview.iso'
        iso_hash = put(self.iso, b'complete ISO')
        put(output / 'SHA256SUMS', f'{iso_hash}  {self.iso.name}\n'.encode())
        version = '0.1.0~finished'
        package = f'windows12-desktop_{version}_all.deb'
        package_hash = put(output / package, b'complete package')
        put(output / 'desktop-SHA256SUMS', f'{package_hash}  {package}\n'.encode())
        put(output / 'windows12-amd64-preview.packages', f'windows12-desktop\t{version}\n'.encode())
        write_record(output / 'input-provenance.json', {'url': f'https://cloud.debian.org/{cloud.name}'})
        write_record(output / 'run.json', {'fresh_run': 'finished', 'resume': False,
                     'disk': str(self.disk), 'run_work': str(self.disk.parent), 'output': str(output),
                     'active_run_nonce': '0' * 32, 'source_sha256': source_hash,
                     'command': ['qemu', '-drive', f'file={self.disk},if=virtio,format=qcow2']})
        write_record(self.audit, {'audit_passed': True, 'outcome': 'content-audit-passed',
                     'iso': str(self.iso), 'output': str(self.audit.parent), 'iso_sha256': iso_hash,
                     'source_archive': str(self.paths['checks']), 'source_sha256': source_hash,
                     'expected_package_version': version})

    def test_discard_profile_requires_exact_drive(self):
        path = self.paths['output'] / 'run.json'
        record = json.loads(path.read_text())
        record['command'][-1] += ',discard=unmap'
        path.write_text(json.dumps(record))
        self.assertFalse(retire('finished', None, False)['applied'])
        record['command'][-1] += ',snapshot=on'
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, 'Run record'):
            retire('finished', None, False)

    def test_dry_run_then_apply_preserves_evidence(self):
        result = retire('finished', None, False)
        self.assertFalse(result['applied'])
        self.assertTrue(self.disk.is_file())
        self.assertFalse(self.receipt.exists())
        self.assertTrue(retire('finished', None, True)['applied'])
        self.assertFalse(self.disk.exists())
        states = [json.loads(row)['state'] for row in self.receipt.read_text().splitlines()]
        self.assertEqual(states, ['prepared', 'removed'])
        self.assertTrue(self.audit.is_file())
        self.assertTrue(self.iso.is_file())
        self.assertTrue(self.paths['checks'].is_file())

    def test_refuses_changed_iso_and_retained_backing_child(self):
        child = self.audit.parent / 'review-disk.img'
        qcow(child, os.path.relpath(self.disk, child.parent))
        with self.assertRaisesRegex(ValueError, 'Retained QCOW2'):
            retire('finished', None, True)
        child.unlink()
        self.iso.write_bytes(b'wrong ISO')
        with self.assertRaisesRegex(ValueError, 'digest changed'):
            retire('finished', None, True)
        self.assertTrue(self.disk.is_file())
        self.assertFalse(self.receipt.exists())

    def test_refuses_locked_runner_and_live_qmp_fifo(self):
        with self.lock.open() as runner:
            fcntl.flock(runner.fileno(), fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, 'holds runner.lock'):
                retire('finished', None, True)
        command = self.lock.with_name('qmp.in')
        os.mkfifo(command)
        os.mkfifo(self.lock.with_name('qmp.out'))
        fd = os.open(command, os.O_RDONLY | os.O_NONBLOCK)
        try:
            with self.assertRaisesRegex(ValueError, 'QMP listener is active'):
                retire('finished', None, True)
        finally:
            os.close(fd)
        self.assertTrue(self.disk.is_file())
        self.assertFalse(self.receipt.exists())

    def test_refuses_unsuccessful_build_symlink_and_nonunique_disk(self):
        status = self.paths['output'] / 'build.exit'
        status.write_text('1\n')
        with self.assertRaisesRegex(ValueError, 'exit 0'):
            retire('finished', None, True)
        status.write_text('0\n')
        alias = self.disk.with_name('alias')
        os.link(self.disk, alias)
        with self.assertRaisesRegex(ValueError, 'Single-link'):
            retire('finished', None, True)
        self.disk.unlink()
        self.disk.symlink_to(alias)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            retire('finished', None, True)
        self.assertTrue(alias.is_file())
        self.assertFalse(self.receipt.exists())
