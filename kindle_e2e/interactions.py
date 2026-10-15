"""Reversible, physical-WAF interaction checks for each Kindle app."""

import importlib.util
import time
from datetime import datetime, timezone

from .device import APPS, Device, wait_for, workspace_root
from .fixture import KindleFixture
from .selectors import (frame_region, icon_point, kpod_control, ksync_form_submit,
                        text_point, text_points, token_points)
from .smoke import _power, _status, _write_report
from .vision import ocr, visible, wait_text


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _kmux(device):
    before = device.status()
    original = (before.get("activeHost"), before.get("composeDraft"), before.get("proxyUrl"))
    # The overlay title sits below the tab bar; terminal text is farther down.
    def showing():
        png = device.screenshot()
        words = ocr(png)
        title = text_points(words, "Settings",
                            frame_region(png, right=.3, top=.12, bottom=.19))
        proxy = text_points(words, "Proxy URL",
                            frame_region(png, right=.4, top=.16, bottom=.23))
        return len(title) == 1 and len(proxy) == 1
    initial = showing()
    try:
        if not initial:
            device.tap(*icon_point(device.screenshot(), "kmux", "settings_tab"), pause=700)
            wait_for(showing, lambda value: value is True, "kmux Settings opened", 20, 1)
        png = device.screenshot()
        diagnose = text_point(ocr(png), "Diagnose",
                              frame_region(png, right=.4, top=.33, bottom=.44))
        device.tap(*diagnose, pause=700)
        wait_for(device.status, lambda state: isinstance(state.get("diagnose"), dict)
                 and state["diagnose"].get("running") is False,
                 "kmux Diagnose result", 30, 1)
        wait_for(lambda: ocr(device.screenshot()),
                 lambda words: visible(words, "ok proxy") or visible(words, "fail proxy"),
                 "visible kmux Diagnose result", 20, 1)
    finally:
        if showing() != initial:
            control = "settings_tab" if initial else "overlay_close"
            device.tap(*icon_point(device.screenshot(), "kmux", control), pause=700)
    wait_for(showing, lambda value: value == initial, "kmux Settings restored", 20, 1)
    after = device.status()
    if (after.get("activeHost"), after.get("composeDraft"), after.get("proxyUrl")) != original:
        raise AssertionError("kmux settings navigation changed session or draft")
    return ["Settings opened", "Diagnose result visible", "view and session restored"]


def _kpod(device):
    geometry = _module("kpod_e2e_geometry", workspace_root() / "kpod/tests/e2e/geometry.py")
    before = device.status()
    original = (before.get("currentId"), [item.get("id") for item in before.get("playlist") or []],
                before.get("compact"))

    def controls(name="upnext"):
        return kpod_control(device.screenshot(), geometry, name)

    point, initial = controls()
    try:
        device.tap(*point, pause=700)
        wait_for(lambda: controls()[1], lambda value: value != initial,
                 "kpod Up Next toggle", 20, 1)
        device.tap(*controls("explore")[0], pause=700)
        wait_text(device, "All feeds", timeout=20)
        device.tap(*controls()[0], pause=700)
        wait_for(lambda: controls()[1], lambda value: value is True,
                 "kpod return to Up Next", 20, 1)
    finally:
        if controls()[1] != initial:
            device.tap(*controls()[0], pause=700)
    wait_for(lambda: controls()[1], lambda value: value == initial,
             "kpod Up Next restored", 20, 1)
    after = device.status()
    restored = (after.get("currentId"), [item.get("id") for item in after.get("playlist") or []],
                after.get("compact"))
    if restored != original:
        raise AssertionError("kpod navigation changed queue or compact preference")
    return ["Up Next opened", "Explore opened", "player view and queue restored"]


def _ksync(device):
    before = device.status()
    if before.get("state") in ("running", "stopping"):
        raise RuntimeError("ksync is busy; interaction check requires an idle sync")
    catalog_hash = device.ssh("md5sum /mnt/us/ksync/var/catalogs.json").stdout.split()[0]
    png = device.screenshot()
    words = ocr(png)
    if visible(words, "OPDS URL"):
        raise RuntimeError("ksync Add form is already open")
    add = text_point(words, "Add catalog")
    try:
        device.tap(*add, pause=700)
        wait_text(device, "OPDS URL", timeout=20)
        wait_text(device, "Cancel", timeout=20)
        png = device.screenshot()
        cancel = text_point(ocr(png), "Cancel")
        device.tap(*ksync_form_submit(png, cancel), pause=700)
        wait_text(device, "required", timeout=20)
    finally:
        if visible(ocr(device.screenshot()), "OPDS URL"):
            # Cancel is the only safe form action; never submit a catalog.
            device.tap(*text_point(ocr(device.screenshot()), "Cancel"), pause=700)
    wait_text(device, "OPDS URL", present=False, timeout=20)
    after = device.status()
    after_hash = device.ssh("md5sum /mnt/us/ksync/var/catalogs.json").stdout.split()[0]
    if after_hash != catalog_hash or after.get("catalogs") != before.get("catalogs"):
        raise AssertionError("ksync catalog configuration changed")
    return ["Add catalog opened", "empty form rejected", "form cancelled", "catalogs unchanged"]


def _tailscale(device):
    before = device.status()
    if before.get("running") is not True or before.get("backendState") != "Running":
        raise RuntimeError("Tailscale must already be connected")
    png = device.screenshot()
    point = text_point(ocr(png), "Refresh",
                       frame_region(png, left=.75, top=.13, bottom=.26))
    seen = before.get("updatedAt")
    if type(seen) is not int:
        raise AssertionError("Tailscale updatedAt is missing")
    while time.time() <= seen:
        time.sleep(.2)
    for _ in range(2):
        device.tap(*point, pause=700)
        state = wait_for(device.status,
                         lambda value: value.get("updatedAt", 0) > seen and
                         value.get("running") is True and value.get("backendState") == "Running",
                         "Tailscale Refresh status", 25, 1)
        seen = state["updatedAt"]
        while time.time() <= seen:
            time.sleep(.2)
    wait_text(device, "LAST UPDATED", timeout=20)
    return ["Refresh repeated", "timestamps advanced", "connection retained"]


def _kfin(device):
    before = device.status()
    original = (before.get("has_key"),
                [(item.get("symbol"), item.get("tags")) for item in before.get("items") or []])
    words = ocr(device.screenshot())
    initial_settings = visible(words, "Settings")
    if not initial_settings and not visible(words, "China market"):
        raise RuntimeError("kfin is not on its watchlist or Settings screen")
    try:
        if initial_settings:
            device.tap(*icon_point(device.screenshot(), "kfin", "home_button"), pause=700)
            wait_text(device, "China market", timeout=20)
        png = device.screenshot()
        words = ocr(png)
        headings = text_points(words, "Watchlist")
        if not headings:
            raise AssertionError("kfin watchlist heading is not visible")
        heading = max(headings, key=lambda point: point[1])
        width, height = frame_region(png)[:2]
        watch_region = (width, height, 0, (heading[1] + 15) / height, .65, 1)
        chosen = None
        for item in before.get("items") or []:
            symbol = item.get("symbol") or ""
            candidates = token_points(words, symbol, watch_region) if symbol else []
            if "." in symbol:
                candidates.extend(text_points(words, symbol.replace(".", " "), watch_region))
            if len(set(candidates)) == 1:
                chosen = candidates[0]
                break
        if chosen is None:
            raise AssertionError("one visible watchlist item is required for kfin detail check")
        device.tap(*chosen, pause=700)
        wait_text(device, "Save tags", timeout=20)
        detail = device.screenshot()
        device.tap(*text_point(ocr(detail), "Home",
                               frame_region(detail, top=.07, bottom=.22)), pause=700)
        wait_text(device, "China market", timeout=20)
        device.tap(*icon_point(device.screenshot(), "kfin", "settings_gear"), pause=700)
        wait_text(device, "Settings", timeout=20)
        wait_text(device, "Diagnostics", timeout=20)
        wait_text(device, "Save key", timeout=20)
    finally:
        png = device.screenshot()
        home = text_points(ocr(png), "Home", frame_region(png, top=.07, bottom=.22))
        if len(home) == 1:
            device.tap(*home[0], pause=700)
        current_settings = visible(ocr(device.screenshot()), "Settings")
        if current_settings != initial_settings:
            control = "settings_gear" if initial_settings else "home_button"
            device.tap(*icon_point(device.screenshot(), "kfin", control), pause=700)
    wait_text(device, "Settings" if initial_settings else "China market", timeout=20)
    after = device.status()
    restored = (after.get("has_key"),
                [(item.get("symbol"), item.get("tags")) for item in after.get("items") or []])
    if restored != original:
        raise AssertionError("kfin navigation changed watchlist or key state")
    return ["watchlist detail opened", "Settings diagnostics visible",
            "starting view restored", "watchlist unchanged"]


SCENARIOS = {"kmux": _kmux, "kpod": _kpod, "ksync": _ksync,
             "tailscale": _tailscale, "kfin": _kfin}


def run_interactions(apps, report_path, host=None, device_factory=Device):
    """Run real taps, verify each transition, and stop at the first failure."""
    report = {"kind": "kindle-device-interactions",
              "started_utc": datetime.now(timezone.utc).isoformat(), "apps": []}
    for app in apps:
        if app not in SCENARIOS:
            raise ValueError("unknown app: " + app)
        device = device_factory(app, host=host)
        result = {"app": app, "ok": False}
        report["apps"].append(result)
        started = time.monotonic()
        stage = "baseline"
        error = None
        try:
            before = (device.active_app(), _power(device))
            result["foreground_before"], result["screen_saver_before"] = before
            with KindleFixture(device):
                stage = "launch"
                device.open()
                if device.active_app() != APPS[app][0]:
                    raise AssertionError("app did not remain in the foreground")
                _status(app, device.status())
                stage = "interaction"
                result["checks"] = SCENARIOS[app](device)
            stage = "restore"
            after = (device.active_app(), _power(device))
            result["foreground_after"], result["screen_saver_after"] = after
            if after != before:
                raise AssertionError("foreground or screen-saver setting changed")
            result["ok"] = True
        except BaseException as caught:
            error = caught
            result["failed_at"] = stage
            result["error_type"] = type(caught).__name__
            try:
                result["foreground_after"] = device.active_app()
                result["screen_saver_after"] = _power(device)
            except Exception:
                result["restoration_observation"] = "unavailable"
        finally:
            result["duration_s"] = round(time.monotonic() - started, 3)
            _write_report(report_path, report)
        if error is not None:
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise error
            raise RuntimeError("{} interaction failed at {} ({}); see {}".format(
                app, stage, type(error).__name__, report_path)) from error
        print("{}: reversible UI interaction and restoration passed".format(app), flush=True)
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    _write_report(report_path, report)
    return report
