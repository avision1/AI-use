"""Overlay contract checks. Run inside the contained build/test VM only.

    python3 -B -m unittest discover -s tests -v

Browser execution is mocked. These checks do not establish Microsoft service,
KDE GUI, installation, or hardware compatibility.
"""
import ast
import configparser
import contextlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import runpy
import shlex
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

PROJECT = Path(__file__).resolve().parents[1]
IMAGE = PROJECT / "image"
WEBAPP = IMAGE / "usr/local/bin/windows12-webapp"
WELCOME = IMAGE / "usr/local/bin/windows12-welcome"
WINDOWS_APPS = IMAGE / "usr/local/bin/windows12-windows-apps"
FEEDBACK = IMAGE / "usr/local/bin/windows12_launcher_feedback.py"


def load_launcher(path, name):
    # Direct execution adds the launcher directory to Python's import path.
    with patch.object(sys, "path", [str(path.parent), *sys.path]):
        return runpy.run_path(str(path), run_name=name)


class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_launcher(WEBAPP, "overlay_test_webapp")
        cls.command = staticmethod(cls.module["command"])
        cls.main = staticmethod(cls.module["main"])

    def test_allowlist_is_explicit_https_microsoft_services(self):
        apps = self.module["APPS"]
        self.assertEqual(set(apps), {"office", "word", "excel", "powerpoint", "outlook", "onedrive", "teams"})
        for key, (label, url) in apps.items():
            with self.subTest(app=key):
                parsed = urlparse(url)
                self.assertEqual(parsed.scheme, "https")
                self.assertIn(parsed.hostname, {
                    "www.microsoft365.com", "word.cloud.microsoft", "excel.cloud.microsoft",
                    "powerpoint.cloud.microsoft", "outlook.office.com", "onedrive.live.com", "teams.microsoft.com",
                })
                self.assertFalse(parsed.username)
                self.assertFalse(parsed.password)
                self.assertIn("web", label.lower())

    def test_chromium_preferred_to_firefox(self):
        finder = Mock(side_effect=lambda name: {"chromium": "/browser/chromium", "firefox": "/browser/firefox"}.get(name))
        argv = self.command("word", find=finder)
        self.assertEqual(argv[0], "/browser/chromium")
        self.assertIn("--app=https://word.cloud.microsoft/", argv)
        self.assertIn("--class=windows12-word", argv)
        self.assertNotIn("--no-sandbox", argv)
        self.assertNotIn("firefox", [call.args[0] for call in finder.call_args_list])

    def test_each_chromium_family_fallback(self):
        for browser in ("chromium-browser", "google-chrome", "microsoft-edge"):
            with self.subTest(browser=browser):
                argv = self.command("excel", find=lambda name: "/browser/" + name if name == browser else None)
                self.assertEqual(argv[0], "/browser/" + browser)
                self.assertIn("--app=https://excel.cloud.microsoft/", argv)

    def test_firefox_esr_preferred_and_plain_firefox_fallback(self):
        for browser in ("firefox-esr", "firefox"):
            with self.subTest(browser=browser):
                argv = self.command("outlook", find=lambda name: "/browser/" + name if name == browser else None)
                self.assertEqual(argv, ["/browser/" + browser, "--new-window", "https://outlook.office.com/mail/"])

    def test_missing_browser_reports_actionable_error(self):
        with self.assertRaisesRegex(RuntimeError, "No supported browser"):
            self.command("office", find=lambda name: None)
        stderr = io.StringIO()
        with patch.object(sys, "argv", [str(WEBAPP), "office"]), patch.dict(self.main.__globals__, {"command": Mock(side_effect=RuntimeError("No supported browser"))}), contextlib.redirect_stderr(stderr):
            self.assertEqual(self.main(), 1)
        self.assertIn("No supported browser", stderr.getvalue())

    def test_arbitrary_ids_rejected_before_browser_lookup(self):
        for value in ("https://example.invalid", "word;touch bad", "$(id)", "../word", "WORD"):
            with self.subTest(value=value):
                finder = Mock()
                with self.assertRaises(KeyError):
                    self.command(value, find=finder)
                finder.assert_not_called()
                resolver = Mock()
                with patch.object(sys, "argv", [str(WEBAPP), value]), patch.dict(self.main.__globals__, {"command": resolver}), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        self.main()
                self.assertEqual(error.exception.code, 2)
                resolver.assert_not_called()

    def test_root_refused_without_exec(self):
        with patch.object(sys, "argv", [str(WEBAPP), "word"]), patch.dict(self.main.__globals__, {"command": Mock(return_value=["/browser/chromium", "--app=https://word.cloud.microsoft/"])}), patch("os.geteuid", return_value=0), patch("os.execv") as execute, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.main(), 1)
            execute.assert_not_called()

    def test_nonroot_exec_preserves_argument_boundaries(self):
        # A path with spaces/shell punctuation must remain one executable path.
        argv = ["/browser/path with spaces;not-a-shell", "--app=https://word.cloud.microsoft/"]
        with patch.object(sys, "argv", [str(WEBAPP), "word"]), patch.dict(self.main.__globals__, {"command": Mock(return_value=argv)}), patch("os.geteuid", return_value=1000), patch("os.execv") as execute:
            self.main()
            execute.assert_called_once_with(argv[0], argv)

    def test_print_command_is_json_and_never_executes(self):
        argv = ["/browser/chromium", "--app=https://word.cloud.microsoft/"]
        stdout = io.StringIO()
        with patch.object(sys, "argv", [str(WEBAPP), "word", "--print-command"]), patch.dict(self.main.__globals__, {"command": Mock(return_value=argv)}), patch("os.execv") as execute, contextlib.redirect_stdout(stdout):
            self.assertEqual(self.main(), 0)
            execute.assert_not_called()
        self.assertEqual(json.loads(stdout.getvalue()), argv)

    def test_no_shell_execution_or_disabled_browser_sandbox(self):
        for script in (WEBAPP, WELCOME, WINDOWS_APPS, FEEDBACK):
            source = script.read_text()
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute):
                        self.assertNotIn(node.func.attr, {"system", "popen"}, script.name)
                    for keyword in node.keywords:
                        if keyword.arg == "shell":
                            self.assertIsInstance(keyword.value, ast.Constant)
                            self.assertFalse(keyword.value.value)
            self.assertNotIn("--no-sandbox", source)
            self.assertNotIn("--ignore-certificate-errors", source)


class WindowsAppsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_launcher(WINDOWS_APPS, "overlay_test_windows_apps")
        cls.command = staticmethod(cls.module["bottles_command"])

    def test_missing_flatpak_does_not_query_or_install(self):
        run = Mock()
        self.assertIsNone(self.command(find=lambda _: None, run=run))
        run.assert_not_called()

    def test_user_install_preferred_without_system_query(self):
        run = Mock(return_value=Mock(returncode=0))
        self.assertEqual(self.command(find=lambda _: "/bin/flatpak", run=run),
                         ["/bin/flatpak", "run", "--user", "com.usebottles.bottles"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0],
                         ["/bin/flatpak", "info", "--user", "com.usebottles.bottles"])

    def test_system_install_selected_when_user_absent(self):
        run = Mock(side_effect=[Mock(returncode=1), Mock(returncode=0)])
        self.assertEqual(self.command(find=lambda _: "/bin/flatpak", run=run),
                         ["/bin/flatpak", "run", "--system", "com.usebottles.bottles"])
        self.assertEqual(run.call_count, 2)

    def test_absent_installs_do_not_add_remote_or_download(self):
        run = Mock(return_value=Mock(returncode=1))
        self.assertIsNone(self.command(find=lambda _: "/bin/flatpak", run=run))
        self.assertTrue(all(call.args[0][1] == "info" for call in run.call_args_list))

    def test_query_failure_uses_other_scope(self):
        run = Mock(side_effect=[OSError("query failed"), Mock(returncode=0)])
        self.assertEqual(self.command(find=lambda _: "/bin/flatpak", run=run)[2], "--system")

    def test_root_does_not_query_flatpak_or_open_setup(self):
        main = self.module["main"]
        query, setup = Mock(), Mock(spec=Path)
        with (
            patch.object(sys, "argv", ["windows12-windows-apps"]),
            patch("os.geteuid", return_value=0),
            patch.dict(main.__globals__, {"bottles_command": query, "SETUP_PAGE": setup}),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(), 1)
        query.assert_not_called()
        setup.is_file.assert_not_called()

    def test_missing_bottles_opens_package_guide_independent_of_cache(self):
        main = self.module["main"]
        installed = Path("/usr/local/share/windows12/windows-apps.html")
        self.assertEqual(main.__globals__["SETUP_PAGE"], installed)
        page = IMAGE / installed.relative_to("/")
        self.assertIn("default-src 'none'", page.read_text())
        with (
            patch.object(sys, "argv", ["windows12-windows-apps"]),
            patch("os.geteuid", return_value=1000),
            patch.dict("os.environ", {"XDG_CACHE_HOME": "/untrusted-cache"}),
            patch.dict(main.__globals__, {"bottles_command": Mock(return_value=None), "SETUP_PAGE": page}),
            patch.object(Path, "mkdir", side_effect=AssertionError("unexpected cache write")),
            patch("shutil.which", return_value="/usr/bin/xdg-open"),
            patch("os.execv") as execute,
        ):
            main()
        execute.assert_called_once_with("/usr/bin/xdg-open", ["/usr/bin/xdg-open", page.as_uri()])


class AssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        for key in ("href", "src"):
            if key in attributes:
                self.references.append(attributes[key])
        if tag == "script":
            self.scripts.append(attributes)


class DesktopAssetTests(unittest.TestCase):
    def test_desktop_launchers_match_curated_services_and_local_commands(self):
        module = load_launcher(WEBAPP, "overlay_test_assets")
        services = set()
        entries = sorted((IMAGE / "usr/share/applications").glob("windows12-*.desktop"))
        self.assertEqual(len(entries), len(module["APPS"]) + 2)
        for path in entries:
            with self.subTest(entry=path.name):
                parser = configparser.ConfigParser(interpolation=None, strict=True)
                parser.optionxform = str
                parser.read(path)
                entry = parser["Desktop Entry"]
                self.assertEqual(entry["Type"], "Application")
                self.assertEqual(entry["Terminal"], "false")
                argv = shlex.split(entry["Exec"])
                self.assertTrue(argv[0].startswith("/usr/local/bin/"))
                executable = IMAGE / argv[0].lstrip("/")
                self.assertTrue(executable.is_file(), str(executable))
                self.assertEqual(entry["TryExec"], argv[0])
                self.assertEqual(argv[-1], "--desktop-entry")
                argv = argv[:-1]
                if argv[0] == "/usr/local/bin/windows12-webapp":
                    self.assertEqual(entry["Categories"], "Office;")
                    self.assertEqual(len(argv), 2)
                    self.assertIn(argv[1], module["APPS"])
                    self.assertNotIn(argv[1], services)
                    services.add(argv[1])
                    self.assertIn("web", entry["Name"].lower())
                elif path.name == "windows12-windows-apps.desktop":
                    self.assertEqual(entry["Categories"], "Utility;")
                    self.assertEqual(argv, ["/usr/local/bin/windows12-windows-apps"])
                    self.assertTrue(executable.stat().st_mode & 0o111)
                    self.assertIn("Windows", entry["Name"])
                else:
                    self.assertEqual(path.name, "windows12-welcome.desktop")
                    self.assertEqual(entry["Categories"], "Documentation;Utility;")
                    self.assertEqual(argv, ["/usr/local/bin/windows12-welcome"])
        self.assertEqual(services, set(module["APPS"]))

    def test_double_click_explicitly_configured(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(IMAGE / "etc/skel/.config/kdeglobals")
        self.assertEqual(parser["KDE"]["SingleClick"], "false")

    def test_welcome_defaults_only_seed_the_bundled_version(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(IMAGE / "etc/skel/.config/plasma-welcomerc")
        self.assertEqual(parser.sections(), ["General"])
        self.assertEqual(dict(parser["General"]), {"LastSeenVersion": "6.3.4"})

    def test_familiar_shortcuts_keep_existing_alternatives(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(IMAGE / "etc/skel/.config/kglobalshortcutsrc")
        self.assertEqual(parser["kwin"]["Overview"], r"Meta+W\tMeta+Tab,Meta+W,Toggle Overview")
        self.assertEqual(
            parser["services][org.kde.krunner.desktop"]["_launch"].split(r"\t"),
            ["Alt+Space", "Alt+F2", "Search", "Meta+R"],
        )
        spectacle = parser["services][org.kde.spectacle.desktop"]
        self.assertEqual(spectacle["_launch"], "Print")
        self.assertEqual(spectacle["RectangularRegionScreenShot"].split(r"\t"), ["Meta+Shift+Print", "Meta+Shift+S"])
        self.assertEqual(spectacle["RecordRegion"], "Meta+Shift+R")
        self.assertEqual(
            parser["services][org.kde.plasma-systemmonitor.desktop"]["_launch"].split(r"\t"),
            ["Meta+Esc", "Ctrl+Shift+Esc"],
        )
        self.assertEqual(parser["services][systemsettings.desktop"]["_launch"].split(r"\t"), ["Tools", "Meta+I"])

    def test_fresh_accounts_default_to_chromium(self):
        mimeapps_path = "/etc/skel/.config/mimeapps.list"
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(IMAGE / mimeapps_path.lstrip("/"))
        self.assertEqual(
            dict(parser["Default Applications"]),
            {
                "application/pdf": "okularApplication_pdf.desktop;",
                "text/html": "chromium.desktop;firefox-esr.desktop;",
                "x-scheme-handler/http": "chromium.desktop;firefox-esr.desktop;",
                "x-scheme-handler/https": "chromium.desktop;firefox-esr.desktop;",
            },
        )
        packager = runpy.run_path(str(PROJECT / "scripts/package-desktop.py"), run_name="overlay_test_packager")
        self.assertIn(mimeapps_path.encode(), packager["CONFFILES"].splitlines())

    def test_fresh_history_page_adds_disk_rates_to_stock_charts(self):
        history_path = "/etc/skel/.local/share/plasma-systemmonitor/history.page"
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(IMAGE / history_path.lstrip("/"))
        face = "Face-Windows12DiskActivity"
        self.assertEqual(set(parser.sections()), {
            f"{face}][Appearance", f"{face}][Sensors",
            f"{face}][org.kde.ksysguard.linechart][General",
            "page][row-6", "page][row-7", "page][row-7][column-0",
            "page][row-7][column-0][section-0",
        })
        self.assertEqual(parser[f"{face}][Appearance"]["chartFace"], "org.kde.ksysguard.linechart")
        self.assertEqual(json.loads(parser[f"{face}][Sensors"]["highPrioritySensorIds"]),
                         ["disk/all/read", "disk/all/write"])
        self.assertEqual(parser["page][row-7][column-0][section-0"]["face"], face)
        title = parser["page][row-6"]["Title"]
        self.assertEqual(title, "Disk Activity")
        guide = (IMAGE / "usr/local/share/windows12/welcome.html").read_text()
        self.assertIn(f"<strong>{title}</strong>", guide)
        packager = runpy.run_path(str(PROJECT / "scripts/package-desktop.py"), run_name="overlay_test_packager")
        self.assertIn(history_path.encode(), packager["CONFFILES"].splitlines())

    def test_welcome_local_assets_and_no_active_scripts(self):
        page = IMAGE / "usr/local/share/windows12/welcome.html"
        self.assertTrue(page.is_file())
        source = page.read_text()
        parser = AssetParser()
        parser.feed(source)
        self.assertFalse(parser.scripts)
        self.assertIn("Content-Security-Policy", source)
        for reference in parser.references:
            parsed = urlparse(reference)
            if parsed.scheme:
                self.assertEqual(parsed.scheme, "https")
            elif not reference.startswith("#"):
                asset = (IMAGE / reference.lstrip("/")) if reference.startswith("/") else (page.parent / reference)
                self.assertTrue(asset.resolve().is_relative_to(IMAGE.resolve()))
                self.assertTrue(asset.is_file(), str(asset))

    def test_wallpaper_metadata_svg_and_layout_reference(self):
        wallpaper = IMAGE / "usr/share/wallpapers/Windows12"
        metadata = json.loads((wallpaper / "metadata.json").read_text())
        self.assertEqual(metadata["KPlugin"]["Id"], "Windows12")
        svg = wallpaper / "contents/images/3840x2160.svg"
        root = ET.parse(svg).getroot()
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertTrue(root.get("viewBox") or (root.get("width") and root.get("height")))
        for element in root.iter():
            self.assertNotEqual(element.tag.rsplit("}", 1)[-1], "script")
            for key, value in element.attrib.items():
                if key.rsplit("}", 1)[-1] == "href":
                    self.assertTrue(value.startswith("#"), "Wallpaper must not load external resources")
        layout = IMAGE / "usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates/windows12-layout.js"
        source = layout.read_text()
        marker_path = "/etc/skel/.config/windows12-desktoprc"
        marker = configparser.ConfigParser(interpolation=None)
        marker.optionxform = str
        marker.read(IMAGE / marker_path.lstrip("/"))
        self.assertEqual(dict(marker["Windows12InitialLayout"]), {"State": "pending"})
        packager = runpy.run_path(str(PROJECT / "scripts/package-desktop.py"), run_name="overlay_test_packager")
        self.assertIn(marker_path.encode(), packager["CONFFILES"].splitlines())
        self.assertIn('userDataPath() + "/.config/windows12-desktoprc"', source)
        self.assertIn('ConfigFile(markerPath, "Windows12InitialLayout")', source)
        guards = (
            'if (!fileExists(markerPath))',
            'if (marker.readEntry("State") !== "pending")',
            'marker.writeEntry("State", "consumed")',
        )
        for guard in guards:
            self.assertLess(source.index(guard), source.index("panels()"))
            self.assertLess(source.index(guard), source.index("desktops()"))
        for reference in re.findall(r'file://(/[^"\s]+)', source):
            self.assertTrue((IMAGE / reference.lstrip("/")).is_file(), reference)
        for app in re.findall(r'applications:(windows12-[^"\s]+)', source):
            self.assertTrue((IMAGE / "usr/share/applications" / app).is_file(), app)
        self.assertIn('applicationExists("chromium.desktop") ? "chromium.desktop" : "firefox-esr.desktop"', source)
        self.assertIn('"applications:" + browser', source)
        self.assertIn("applications:libreoffice-startcenter.desktop", source)
        self.assertNotIn("applications:windows12-office.desktop", source)


class WelcomeLauncherTests(unittest.TestCase):
    def test_root_refused(self):
        module = load_launcher(WELCOME, "overlay_test_welcome")
        main = module["main"]
        page = Mock()
        page.is_file.return_value = True
        with patch.dict(main.__globals__, {"Path": Mock(return_value=page)}), patch("shutil.which", return_value="/usr/bin/xdg-open"), patch("os.geteuid", return_value=0), patch("os.execv") as execute, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
            execute.assert_not_called()

    def test_failed_opener_reports_failure_without_traceback(self):
        module = load_launcher(WELCOME, "overlay_test_welcome_exec_error")
        main = module["main"]
        page = Mock()
        page.is_file.return_value = True
        page.as_uri.return_value = "file:///usr/local/share/windows12/welcome.html"
        stderr = io.StringIO()
        with patch.dict(main.__globals__, {"Path": Mock(return_value=page)}), patch("shutil.which", return_value="/usr/bin/xdg-open"), patch("os.geteuid", return_value=1000), patch("os.execv", side_effect=OSError("opener failed")), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(), 1)
        self.assertIn("opener failed", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_missing_help_or_opener_reports_failure(self):
        for page_exists, opener in ((False, "/usr/bin/xdg-open"), (True, None)):
            with self.subTest(page_exists=page_exists, opener=opener):
                module = load_launcher(WELCOME, "overlay_test_welcome_missing")
                main = module["main"]
                page = Mock()
                page.is_file.return_value = page_exists
                with patch.dict(main.__globals__, {"Path": Mock(return_value=page)}), patch("shutil.which", return_value=opener), patch("os.execv") as execute, contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(), 1)
                    execute.assert_not_called()


class LauncherFeedbackTests(unittest.TestCase):
    def test_only_graphical_desktop_entry_failures_show_a_dialog(self):
        fail = load_launcher(FEEDBACK, "overlay_test_feedback")["fail"]
        cases = (
            (True, 1000, {"WAYLAND_DISPLAY": "wayland-0"}, True, True),
            (True, 1000, {"DISPLAY": ":0"}, True, True),
            (False, 1000, {"WAYLAND_DISPLAY": "wayland-0"}, True, False),
            (True, 0, {"DISPLAY": ":0"}, True, False),
            (True, 1000, {}, True, False),
            (True, 1000, {"WAYLAND_DISPLAY": "wayland-0"}, False, False),
        )
        for desktop_entry, uid, env, available, shown in cases:
            with (
                self.subTest(desktop_entry=desktop_entry, uid=uid, env=env, available=available),
                patch("os.geteuid", return_value=uid),
                patch.dict("os.environ", env, clear=True),
                patch("os.access", return_value=available),
                patch("subprocess.Popen") as popup,
                contextlib.redirect_stderr(io.StringIO()) as stderr,
            ):
                self.assertEqual(fail("diagnostic", desktop_entry, "Open Discover."), 1)
                self.assertEqual(stderr.getvalue(), "diagnostic\n")
                if shown:
                    popup.assert_called_once()
                    self.assertEqual(
                        popup.call_args.args[0],
                        ["/usr/bin/kdialog", "--title", "Windows12", "--error", "Open Discover."],
                    )
                else:
                    popup.assert_not_called()

    def test_dialog_start_failure_keeps_the_original_diagnostic(self):
        fail = load_launcher(FEEDBACK, "overlay_test_feedback_fallback")["fail"]
        with (
            patch("os.geteuid", return_value=1000),
            patch.dict("os.environ", {"DISPLAY": ":0"}, clear=True),
            patch("os.access", return_value=True),
            patch("subprocess.Popen", side_effect=FileNotFoundError("missing dialog")),
            contextlib.redirect_stderr(io.StringIO()) as stderr,
        ):
            self.assertEqual(fail("original failure", True, "Open Discover."), 1)
        self.assertEqual(stderr.getvalue(), "original failure\n")

    def test_desktop_entries_opt_into_messages_but_print_command_does_not(self):
        cases = (
            (WEBAPP, ["office", "--desktop-entry"], True),
            (WEBAPP, ["office", "--desktop-entry", "--print-command"], False),
            (WELCOME, ["--desktop-entry"], True),
            (WINDOWS_APPS, ["--desktop-entry"], True),
        )
        for launcher, arguments, desktop_entry in cases:
            main = load_launcher(launcher, "overlay_test_desktop_launch")["main"]
            stubbed = {"fail": Mock(return_value=1)}
            if launcher == WEBAPP:
                stubbed["command"] = Mock(side_effect=RuntimeError("No supported browser"))
            elif launcher == WINDOWS_APPS:
                stubbed["bottles_command"] = Mock(return_value=None)
            else:
                stubbed["Path"] = Mock(return_value=Mock(is_file=Mock(return_value=True)))
            with (
                self.subTest(launcher=launcher.name, arguments=arguments),
                patch.object(sys, "argv", [str(launcher), *arguments]),
                patch.dict(main.__globals__, stubbed),
                patch("os.geteuid", return_value=1000),
                patch("shutil.which", return_value=None),
            ):
                self.assertEqual(main(), 1)
                diagnostic, request_dialog, guidance = stubbed["fail"].call_args.args
                self.assertTrue(diagnostic)
                self.assertEqual(request_dialog, desktop_entry)
                self.assertTrue(guidance)


class LightSessionTests(unittest.TestCase):
    def test_icewm_defaults_are_separate_and_packaged(self):
        config = IMAGE / "etc/skel/.config/icewm"
        package = runpy.run_path(str(PROJECT / "scripts/package-desktop.py"), run_name="light_package")
        self.assertIn('XDG_MENU_PREFIX="plasma-"', (config / "env").read_text().splitlines())
        for name in ("preferences", "menu", "keys", "toolbar", "startup", "env"):
            path = config / name
            self.assertIn(("/" + str(path.relative_to(IMAGE))).encode(), package["CONFFILES"].splitlines())
            self.assertTrue(path.stat().st_size)
        self.assertTrue((config / "startup").stat().st_mode & 0o100)
        self.assertIn("xss-lock -- i3lock", (config / "startup").read_text())
        self.assertIn("windows12-welcome", (config / "menu").read_text())
        self.assertIn("plasma-systemmonitor", (config / "keys").read_text())
        self.assertIn("IceWM Session", (IMAGE / "usr/local/share/windows12/welcome.html").read_text())


if __name__ == "__main__":
    unittest.main()
