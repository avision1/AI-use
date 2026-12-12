"""Exercise desktop batch export inside the guest with a mock office process."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]


class ExportTests(unittest.TestCase):
    def setUp(self):
        if not Path('/run/windows12-build-vm').is_file():
            self.skipTest('Guest only')
        self.export = runpy.run_path(str(PROJECT / 'image/usr/local/bin/windows12-export-pdf'))['export']
        temp = tempfile.TemporaryDirectory(dir=PROJECT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.inputs = [self.folder / name for name in ('Our budget.odt', '-notes & plans.txt')]
        for path in self.inputs:
            path.write_text('fixture')

    def test_one_process_and_no_replacement(self):
        old = self.folder / 'PDF exports'
        old.mkdir()
        prior = old / 'Our budget.pdf'
        prior.write_bytes(b'original')

        def convert(command, **kwargs):
            self.assertEqual(command[-2:], list(map(str, self.inputs)))
            self.assertNotIn('shell', kwargs)
            self.assertTrue(command[1].startswith('-env:UserInstallation=file:'))
            dest = Path(command[command.index('--outdir') + 1])
            for doc in self.inputs:
                (dest / doc.with_suffix('.pdf').name).write_bytes(b'%PDF-1.7')

        with patch.object(subprocess, 'run', side_effect=convert) as process:
            result = self.export(self.inputs)
        self.assertEqual(process.call_count, 1)
        self.assertEqual(result.name, 'PDF exports 2')
        self.assertEqual(prior.read_bytes(), b'original')

    def test_reject_collisions_and_missing_inputs(self):
        duplicate = self.folder / 'Our budget.docx'
        duplicate.touch()
        with patch.object(subprocess, 'run') as process:
            for paths in ([], [self.folder / 'missing.txt'], self.inputs + [duplicate]):
                with self.assertRaises(ValueError):
                    self.export(paths)
            process.assert_not_called()

    def test_zero_exit_with_missing_output_is_failure(self):
        with patch.object(subprocess, 'run'), self.assertRaises(ValueError):
            self.export(self.inputs)
        self.assertFalse((self.folder / 'PDF exports').exists())
