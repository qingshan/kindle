"""Command line entry point: run E2E suites and gates, or drive one app."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .device import APPS, Device, Page, workspace_root
from .smoke import run_smoke
from .interactions import run_interactions
from .vision import click_text, ocr

ROOT = workspace_root()
RUNNERS = {
    "kmux": ROOT / "kmux/tests/e2e/kmux_e2e.py",
    "kpod": ROOT / "kpod/tests/e2e/kpod_e2e.py",
    "ksync": ROOT / "ksync/tests/e2e/ksync_e2e.py",
    "tailscale": ROOT / "tailscale/tests/e2e/tailscale_e2e.py",
    "kfin": ROOT / "sanfen/kindle/tests/e2e/kfin_e2e.py",
}
PRIVATE = ("token", "secret", "password", "api_key", "apikey", "authkey", "credential", "draft")


def redacted(value):
    if isinstance(value, dict):
        return {key: ("<redacted>" if any(word in key.lower() for word in PRIVATE)
                      else redacted(item)) for key, item in value.items()}
    if isinstance(value, list):
        return [redacted(item) for item in value]
    return value


def parser():
    p = argparse.ArgumentParser(prog="kindle-browser",
                                description="Run app E2E suites or drive a Kindle WAF through SSH/XTEST")
    p.add_argument("--host", help="SSH alias; defaults to KINDLE_E2E_HOST or kindle")
    p.add_argument("--input-binary", help="path to cross-compiled kindle_xinput")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("apps", help="list supported apps")
    test = sub.add_parser("test", help="run existing host E2E suites")
    test.add_argument("app", choices=["all"] + list(APPS), nargs="?", default="all")
    smoke = sub.add_parser("smoke", help="run live foreground/status/framebuffer checks and restore device state")
    smoke.add_argument("app", choices=["all"] + list(APPS), nargs="?", default="all")
    smoke.add_argument("--report", type=Path, default=Path("target/e2e/device-smoke.json"))
    interact = sub.add_parser("interact", help="run reversible physical-WAF control checks")
    interact.add_argument("app", choices=["all"] + list(APPS), nargs="?", default="all")
    interact.add_argument("--report", type=Path, default=Path("target/e2e/device-interactions.json"))
    for command in ("open", "snapshot", "status", "screenshot", "tap", "press", "type", "click", "text", "wait"):
        s = sub.add_parser(command)
        s.add_argument("app", choices=APPS)
        if command == "screenshot":
            s.add_argument("path", type=Path)
        elif command == "tap":
            s.add_argument("x", type=int)
            s.add_argument("y", type=int)
        elif command in ("press", "type", "click"):
            s.add_argument("value")
        elif command == "wait":
            s.add_argument("field", help="status.json key; dot separates nested keys")
            s.add_argument("value", help="expected value, parsed as JSON when possible")
            s.add_argument("--timeout", type=float, default=30)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "apps":
        print("\n".join(APPS))
        return
    if args.command == "test":
        names = list(APPS) if args.app == "all" else [args.app]
        for name in names:
            runner = RUNNERS[name]
            print("== {} ==".format(name), flush=True)
            subprocess.run([sys.executable, str(runner)], cwd=runner.parents[2], check=True)
        return
    if args.command == "smoke":
        names = list(APPS) if args.app == "all" else [args.app]
        run_smoke(names, args.report, host=args.host)
        print("report: {}".format(args.report))
        return
    if args.command == "interact":
        names = list(APPS) if args.app == "all" else [args.app]
        run_interactions(names, args.report, host=args.host,
                         device_factory=lambda app, host=None: Device(
                             app, host=host, input_binary=args.input_binary))
        print("report: {}".format(args.report))
        return
    device = Device(args.app, args.host, args.input_binary)
    page = Page(device)
    if args.command == "open":
        print(page.open())
    elif args.command in ("status", "snapshot"):
        result = {"app": args.app, "activeApp": device.active_app(), "status": page.snapshot()}
        print(json.dumps(redacted(result), indent=2, ensure_ascii=False))
    elif args.command == "screenshot":
        print(page.screenshot(args.path))
    elif args.command == "tap":
        page.tap(args.x, args.y)
    elif args.command == "press":
        page.press(args.value)
    elif args.command == "type":
        page.type(args.value)
    elif args.command == "click":
        click_text(device, args.value)
    elif args.command == "text":
        print(" ".join(row["text"] for row in ocr(device.screenshot())))
    elif args.command == "wait":
        try:
            expected = json.loads(args.value)
        except json.JSONDecodeError:
            expected = args.value
        def field(state):
            for key in args.field.split("."):
                state = state.get(key) if isinstance(state, dict) else None
            return state
        result = page.expect(lambda state: field(state) == expected,
                             "{} = {!r}".format(args.field, expected), args.timeout)
        print(json.dumps(redacted(result), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
