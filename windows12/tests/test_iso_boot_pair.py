"""Validate installed boot files separately from live media."""
from pathlib import Path
import runpy
import unittest


class InstalledBootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not Path('/run/windows12-build-vm').is_file():
            raise unittest.SkipTest('Run inside the contained VM')
        audit = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/audit-iso.py'))
        cls.check = staticmethod(audit['installed_boot_pair'])

    def setUp(self):
        self.entries = {
            '/boot': {'mode': 'd'},
            '/vmlinuz': {'mode': 'l', 'target': 'boot/vmlinuz-1'},
            '/initrd.img': {'mode': 'l', 'target': '/boot/initrd.img-1'},
            '/boot/vmlinuz-1': {'mode': '-', 'size': 100},
            '/boot/initrd.img-1': {'mode': '-', 'size': 200},
        }

    def test_pair_and_dangling_link(self):
        self.assertEqual(self.check(self.entries)['initrd_bytes'], 200)
        del self.entries['/boot/initrd.img-1']
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.check(self.entries)

    def test_empty_or_stale_initrd(self):
        self.entries['/boot/initrd.img-1']['size'] = 0
        with self.assertRaises(ValueError):
            self.check(self.entries)
        self.entries['/boot/initrd.img-2'] = {'mode': '-', 'size': 100}
        self.entries['/initrd.img']['target'] = 'boot/initrd.img-2'
        with self.assertRaises(ValueError):
            self.check(self.entries)
