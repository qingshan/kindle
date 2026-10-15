"""Repeatable, read-only live checks for the five Kindle WAFs."""

import hashlib
import json
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

from .device import APPS, Device, PNG_MAGIC
from .fixture import KindleFixture


STATUS_FIELDS = {
    "kmux": {"screen": list, "rows": int, "cols": int},
    "kpod": {"playlist": list, "phase": str},
    "ksync": {"catalogs": list, "state": str},
    "tailscale": {"running": bool, "backendState": str},
    "kfin": {"items": list, "updating": bool},
}


def _power(device):
    value = device.ssh("lipc-get-prop com.lab126.powerd preventScreenSaver").stdout.strip()
    if value not in ("0", "1"):
        raise RuntimeError("invalid screen-saver setting")
    return value


def _frame(png):
    if (not png.startswith(PNG_MAGIC) or len(png) < 45 or
            png[12:16] != b"IHDR" or png[-8:-4] != b"IEND"):
        raise AssertionError("framebuffer is not a PNG with an IHDR header")
    width, height = struct.unpack(">II", png[16:24])
    if (width, height) != (1264, 1680):
        raise AssertionError("unexpected Kindle framebuffer dimensions")
    return {"width": width, "height": height, "sha256": hashlib.sha256(png).hexdigest()}


def _status(app, state):
    if not isinstance(state, dict):
        raise AssertionError("status.json is not a JSON object")
    for key, expected_type in STATUS_FIELDS[app].items():
        if type(state.get(key)) is not expected_type:
            raise AssertionError("{} status field {} has the wrong type".format(app, key))
    return sorted(STATUS_FIELDS[app])


def _write_report(path, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n")
    temporary.replace(path)


def run_smoke(apps, report_path, host=None, device_factory=Device):
    """Run selected apps, stopping on failure after writing a safe report."""
    report = {"kind": "kindle-device-smoke", "started_utc": datetime.now(timezone.utc).isoformat(),
              "apps": []}
    for app in apps:
        if app not in APPS:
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
                stage = "status"
                result["checked_status_fields"] = _status(app, device.status())
                stage = "framebuffer"
                result["framebuffer"] = _frame(device.screenshot())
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
            # Never serialize an exception or status value: they may contain secrets.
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
            raise RuntimeError("{} smoke failed at {} ({}); see {}".format(
                app, stage, type(error).__name__, report_path)) from error
        print("{}: foreground, status, framebuffer, and restoration passed".format(app), flush=True)
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    _write_report(report_path, report)
    return report
