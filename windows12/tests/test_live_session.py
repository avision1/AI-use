"""Exercise the live hook on isolated fixture files in the build guest."""
from pathlib import Path
import subprocess
import tempfile
import unittest

IMAGE = Path(__file__).resolve().parents[1] / 'image'


class LiveSessionTests(unittest.TestCase):
    def check_session(self, cmdline, kib, expected, toolbar=True):
        hook = IMAGE / 'usr/lib/live/config/0086-windows12'
        self.assertTrue(hook.stat().st_mode & 0o111)
        script = hook.read_text().replace('runuser -u user -- ', '')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for prefix in ('/etc/', '/proc/', '/run/', '/usr/', '/home/'):
                script = script.replace(prefix, '@ROOT@' + prefix)
            script = script.replace('@ROOT@', tmp)
            files = {'proc/cmdline': cmdline, 'proc/meminfo': f'MemTotal: {kib} kB',
                     'run/live/medium/live/filesystem.squashfs': '',
                     'etc/sddm.conf': '[Autologin]\nUser=user\nSession=plasma.desktop\n',
                     'usr/share/xsessions/icewm-session.desktop': '',
                     'usr/bin/calamares-install-debian': ''}
            for name, value in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value + '\n')
            (root / 'usr/bin/calamares-install-debian').chmod(0o755)
            (root / 'etc/chromium.d').mkdir()
            config = root / 'home/user/.config/icewm'
            config.mkdir(parents=True)
            for name in ('menu', 'toolbar') if toolbar else ('menu',):
                (config / name).write_text('prog Web chromium chromium\n')
            subprocess.run(['sh', '-ec', script], check=True)
            self.assertIn('Session=' + expected + '.desktop', (root / 'etc/sddm.conf').read_text())
            flags = root / 'etc/chromium.d/windows12-live'
            self.assertEqual(flags.exists(), 'boot=live' in cmdline)
            if flags.exists():
                self.assertEqual(flags.read_text().strip(), 'CHROMIUM_FLAGS="$CHROMIUM_FLAGS --guest"')
            if expected == 'icewm-session':
                for name in ('menu', 'toolbar'):
                    self.assertEqual((config / name).read_text().splitlines()[0],
                                     'prog "Install Debian" system-software-install calamares-install-debian')

    def test_low_memory(self):
        self.check_session('boot=live', 2000000, 'icewm-session')

    def test_overrides_and_large_guest(self):
        self.check_session('boot=live windows12.desktop=plasma', 2000000, 'plasma')
        self.check_session('boot=live windows12.desktop=light', 4000000, 'icewm-session')
        self.check_session('boot=live', 4000000, 'plasma')

    def test_installed_and_missing_toolbar(self):
        self.check_session('quiet', 2000000, 'plasma')
        self.check_session('boot=live', 2000000, 'plasma', toolbar=False)
