import unittest
import os
import subprocess
import tempfile
import json
import struct
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kindle_e2e import APPS, Device, KindleFixture, Page
from kindle_e2e.__main__ import click_text, redacted
from kindle_e2e.smoke import run_smoke
from kindle_e2e.interactions import run_interactions
from kindle_e2e.selectors import (frame_region, icon_point, ksync_form_submit,
                                  text_point, token_points)
from kindle_e2e.vision import visible


class FakeDevice:
    def __init__(self):
        self.states = [{"state": "starting"}, {"state": "ready"}]

    def status(self):
        return self.states.pop(0)


class FakeKindle:
    def __init__(self):
        self.host = "fixture"
        self.active = "com.lab126.KPPMainApp"
        self.power = "1"
        self.files = {"/tmp/snippets.json": b"original\x00bytes"}
        self.events = []

    def active_app(self):
        return self.active

    def prevent_sleep(self, on=True):
        self.events.append(("power", on))
        self.power = "1" if on else "0"

    def ssh(self, command, **kwargs):
        self.events.append(("ssh", command))
        if command.startswith("lipc-get-prop com.lab126.powerd"):
            return SimpleNamespace(stdout=self.power + "\n", returncode=0)
        if command.startswith("lipc-set-prop com.lab126.appmgrd startdefault"):
            self.active = "com.lab126.KPPMainApp"
            return SimpleNamespace(stdout="", returncode=0)
        if command.startswith("test -f "):
            return SimpleNamespace(stdout="", returncode=0 if "/tmp/snippets.json" in self.files else 1)
        if command.startswith("stat -c"):
            return SimpleNamespace(stdout="0 0 644\n", returncode=0)
        if command.startswith("cat /tmp/snippets.json"):
            return SimpleNamespace(stdout=self.files["/tmp/snippets.json"], returncode=0)
        if command.startswith("tmp=$(mktemp /tmp/snippets.json.e2e.XXXXXX)"):
            self.files["/tmp/snippets.json"] = kwargs["input"]
            return SimpleNamespace(stdout=b"", returncode=0)
        if command.startswith("rm -f -- "):
            self.files.pop("/tmp/snippets.json", None)
        return SimpleNamespace(stdout="", returncode=0)


class FakeSmokeKindle(FakeKindle):
    def __init__(self, app, host=None, bad_status=False):
        super().__init__()
        self.app = app
        self.bad_status = bad_status

    def open(self):
        self.active = APPS[self.app][0]

    def status(self):
        if self.bad_status:
            return {"secretToken": "do-not-write-this"}
        return {"items": [], "updating": False, "secretToken": "do-not-write-this"}

    def screenshot(self):
        return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" +
                struct.pack(">II", 1264, 1680) + b"\x00" * 13 +
                b"\x00\x00\x00\x00IEND" + b"\x00" * 4)


class SharedE2ETests(unittest.TestCase):
    def test_all_apps_have_distinct_status_and_app_id(self):
        self.assertEqual(len(APPS), 5)
        self.assertEqual(len(set(APPS.values())), 5)

    def test_page_waits_for_observable_state(self):
        state = Page(FakeDevice()).expect(lambda value: value["state"] == "ready", timeout=1)
        self.assertEqual(state, {"state": "ready"})

    def test_snapshot_redacts_nested_secrets(self):
        value = {"proxyToken": "private", "composeDraft": "private command",
                 "hosts": [{"api_key": "private", "id": "safe"}]}
        self.assertEqual(redacted(value), {"proxyToken": "<redacted>",
                                           "composeDraft": "<redacted>",
                                           "hosts": [{"api_key": "<redacted>", "id": "safe"}]})

    def test_text_click_refuses_ambiguous_matches(self):
        device = Device("ksync")
        device.screenshot = lambda: b"png"
        words = [{"text": "Start", "left": "10", "top": "10", "width": "20",
                  "height": "10", "block_num": "1", "par_num": "1", "line_num": "1"},
                 {"text": "Start", "left": "10", "top": "50", "width": "20",
                  "height": "10", "block_num": "2", "par_num": "1", "line_num": "1"}]
        with patch("kindle_e2e.vision.ocr", return_value=words):
            with self.assertRaisesRegex(RuntimeError, "found 2"):
                click_text(device, "Start")

    def test_visible_matches_whole_normalized_phrase(self):
        words = [{"text": "Add"}, {"text": "catalog"}, {"text": "OPDS"},
                 {"text": "URL:"}]
        self.assertTrue(visible(words, "OPDS URL"))
        self.assertTrue(visible(words, "Add catalog"))
        self.assertFalse(visible(words, "catalogue"))

    def test_text_selector_uses_one_visual_line_and_region(self):
        words = [{"text": "Add", "left": "100", "top": "200", "width": "35", "height": "20"},
                 {"text": "catalog", "left": "142", "top": "202", "width": "75", "height": "20"},
                 {"text": "Add", "left": "100", "top": "900", "width": "35", "height": "20"},
                 {"text": "catalog", "left": "142", "top": "902", "width": "75", "height": "20"}]
        region = (1264, 1680, 0, 0, 1, .35)
        self.assertEqual(text_point(words, "Add catalog", region), (158, 211))
        with self.assertRaisesRegex(RuntimeError, "found 2"):
            text_point(words, "Add catalog")

    def test_icon_selector_scales_matching_frame_and_rejects_other_aspect(self):
        def png(width, height):
            return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" +
                    struct.pack(">II", width, height))
        self.assertEqual(icon_point(png(1264, 1680), "kmux", "settings_tab"), (1155, 165))
        self.assertEqual(icon_point(png(2528, 3360), "kmux", "settings_tab"), (2310, 330))
        self.assertEqual(frame_region(png(1264, 1680), top=.1), (1264, 1680, 0, .1, 1, 1))
        with self.assertRaisesRegex(AssertionError, "aspect ratio"):
            icon_point(png(1680, 1264), "kmux", "settings_tab")

    def test_token_selector_matches_punctuated_symbol_in_watchlist_region(self):
        words = [{"text": "600000.SH", "left": "100", "top": "800",
                  "width": "130", "height": "28"},
                 {"text": "600000.SH", "left": "100", "top": "1200",
                  "width": "130", "height": "28"}]
        self.assertEqual(token_points(words, "600000.SH", (1264, 1680, 0, .45, 1, .65)),
                         [(165, 814)])

    def test_ksync_submit_tracks_cancel_row(self):
        png = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" +
               struct.pack(">II", 1264, 1680))
        self.assertEqual(ksync_form_submit(png, (432, 912)), (212, 912))

    def test_fixture_restores_power_foreground_and_file_after_failure(self):
        device = FakeKindle()
        device.power = "0"
        with self.assertRaisesRegex(AssertionError, "tour failed"):
            with KindleFixture(device) as fixture:
                fixture.preserve_file("/tmp/snippets.json")
                device.files["/tmp/snippets.json"] = b"changed"
                device.active = "dev.qingshan.kmux"
                raise AssertionError("tour failed")
        self.assertEqual(device.power, "0")
        self.assertEqual(device.active, "com.lab126.KPPMainApp")
        self.assertEqual(device.files["/tmp/snippets.json"], b"original\x00bytes")

    def test_fixture_removes_new_temporary_file(self):
        device = FakeKindle()
        device.files.clear()
        with KindleFixture(device, restore_foreground=False) as fixture:
            fixture.preserve_file("/tmp/snippets.json")
            device.files["/tmp/snippets.json"] = b"temporary"
        self.assertNotIn("/tmp/snippets.json", device.files)

    def test_fixture_refuses_unknown_foreground_before_mutation(self):
        device = FakeKindle()
        device.active = "unknown.reader"
        with self.assertRaisesRegex(RuntimeError, "cannot restore Kindle foreground"):
            with KindleFixture(device):
                pass
        self.assertEqual(device.events, [("ssh", "lipc-get-prop com.lab126.powerd preventScreenSaver")])

    def test_atomic_file_restore_preserves_bytes_and_mode(self):
        class LocalDevice:
            def ssh(self, command, **kwargs):
                return subprocess.run(["sh", "-c", command], check=True,
                                      stdout=subprocess.PIPE, **kwargs)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temporary snippets.json"
            path.write_bytes(b"changed")
            KindleFixture(LocalDevice())._restore_file(
                str(path), b"original\x00bytes", [str(os.getuid()), str(os.getgid()), "600"])
            self.assertEqual(path.read_bytes(), b"original\x00bytes")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_live_smoke_report_checks_restoration_without_status_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "smoke.json"
            device = FakeSmokeKindle("kfin")
            result = run_smoke(["kfin"], path,
                               device_factory=lambda app, host=None: device)
            self.assertTrue(result["apps"][0]["ok"])
            self.assertEqual(device.active, "com.lab126.KPPMainApp")
            self.assertEqual(result["apps"][0]["checked_status_fields"], ["items", "updating"])
            self.assertNotIn("do-not-write-this", path.read_text())

    def test_live_smoke_failure_reports_stage_and_restores_device(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "smoke.json"
            device = FakeSmokeKindle("kfin", bad_status=True)
            with self.assertRaisesRegex(RuntimeError, "failed at status"):
                run_smoke(["kfin"], path, device_factory=lambda app, host=None: device)
            report = json.loads(path.read_text())["apps"][0]
            self.assertFalse(report["ok"])
            self.assertEqual(report["failed_at"], "status")
            self.assertEqual(report["foreground_after"], "com.lab126.KPPMainApp")
            self.assertNotIn("do-not-write-this", path.read_text())

    def test_interaction_report_records_checks_and_restoration_without_status_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "interactions.json"
            device = FakeSmokeKindle("kfin")
            with patch("kindle_e2e.interactions.SCENARIOS", {"kfin": lambda _: ["Settings restored"]}):
                result = run_interactions(["kfin"], path,
                                          device_factory=lambda app, host=None: device)
            self.assertTrue(result["apps"][0]["ok"])
            self.assertEqual(result["apps"][0]["checks"], ["Settings restored"])
            self.assertEqual(device.active, "com.lab126.KPPMainApp")
            self.assertEqual(device.power, "1")
            self.assertNotIn("do-not-write-this", path.read_text())

    def test_interaction_failure_records_stage_and_restores_device(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "interactions.json"
            device = FakeSmokeKindle("kfin")
            device.power = "0"
            def fail(_):
                raise AssertionError("do-not-write-this")
            with patch("kindle_e2e.interactions.SCENARIOS", {"kfin": fail}):
                with self.assertRaisesRegex(RuntimeError, "failed at interaction"):
                    run_interactions(["kfin"], path,
                                     device_factory=lambda app, host=None: device)
            report = json.loads(path.read_text())["apps"][0]
            self.assertFalse(report["ok"])
            self.assertEqual(report["failed_at"], "interaction")
            self.assertEqual(report["foreground_after"], "com.lab126.KPPMainApp")
            self.assertEqual(report["screen_saver_after"], "0")
            self.assertNotIn("do-not-write-this", path.read_text())


if __name__ == "__main__":
    unittest.main()
