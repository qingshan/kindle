"""SSH, XTEST, framebuffer, and status helpers shared by Kindle apps."""

import json
import os
import shlex
import subprocess
import time
from pathlib import Path


APPS = {
    "kmux": ("dev.qingshan.kmux", "/var/local/mesquite/kmux/status.json"),
    "kpod": ("dev.qingshan.kpod", "/var/local/mesquite/kpod/status.json"),
    "ksync": ("dev.qingshan.ksync", "/var/local/mesquite/ksync/status.json"),
    "tailscale": ("dev.qingshan.tailscale", "/var/local/mesquite/tailscale/status.json"),
    "kfin": ("dev.qingshan.kfin", "/var/local/mesquite/kfin/status.json"),
}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
               "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3"]


def wait_for(read, predicate, label="state", timeout=30, interval=.5):
    """Poll read() until predicate accepts its value, then return that value.

    The timeout error names only the label: values may contain secrets.
    """
    deadline = time.monotonic() + timeout
    last = None
    while True:
        last = read()
        if predicate(last):
            return last
        if time.monotonic() >= deadline:
            raise TimeoutError("timed out waiting for {}".format(label))
        time.sleep(interval)


def workspace_root():
    """Locate sibling app repos, including when this package is pip-installed."""
    override = os.environ.get("KINDLE_CODE_ROOT")
    if override:
        return Path(override).expanduser()
    candidates = (Path(__file__).resolve().parents[2], Path.home() / "code")
    for candidate in candidates:
        if (candidate / "kmux/tests/e2e/kmux_e2e.py").is_file():
            return candidate
    return candidates[0]


class Device:
    def __init__(self, app, host=None, input_binary=None):
        if app not in APPS:
            raise ValueError("unknown app: " + app)
        self.app = app
        self.app_id, self.status_path = APPS[app]
        self.host = host or os.environ.get("KINDLE_E2E_HOST", "kindle")
        self.input_binary = input_binary or os.environ.get("KINDLE_XINPUT_BINARY")
        self._input_ready = False

    def ssh(self, command, **kwargs):
        kwargs.setdefault("check", True)
        kwargs.setdefault("timeout", 60)
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("text", True)
        return subprocess.run(["ssh"] + SSH_OPTIONS + [self.host, command], **kwargs)

    def status(self):
        return json.loads(self.ssh("cat " + shlex.quote(self.status_path)).stdout)

    def active_app(self):
        return self.ssh("lipc-get-prop com.lab126.appmgrd activeApp").stdout.strip()

    def open(self, timeout=50):
        uri = "app://tech.hackerdude.shell_integration.launcher/mnt/us/documents/{}.sh".format(self.app)
        self.ssh("lipc-set-prop com.lab126.appmgrd start " + shlex.quote(uri))
        stable = 0
        def foreground(value):
            nonlocal stable
            stable = stable + 1 if value == self.app_id else 0
            return stable >= 4
        return wait_for(self.active_app, foreground, self.app + " foreground", timeout, 1)

    def screenshot(self):
        command = 'f=/tmp/kindle-e2e-shot.png; /usr/sbin/screenshot -f "$f" && cat "$f"'
        image = self.ssh(command, text=False).stdout
        if not image.startswith(PNG_MAGIC):
            raise RuntimeError("Kindle framebuffer capture is not a PNG")
        return image

    def prevent_sleep(self, on=True):
        self.ssh("lipc-set-prop com.lab126.powerd preventScreenSaver {}".format(int(on)),
                 check=False)

    def _binary(self):
        if self.input_binary:
            path = Path(self.input_binary).expanduser()
            if path.is_file():
                return path
            raise FileNotFoundError("XTEST input binary: " + str(path))
        base = workspace_root()
        for name in ("kmux", "kpod", "tailscale"):
            path = base / name / "target/kindlehf-x11/bin/kindle_xinput"
            if path.is_file():
                return path
        raise FileNotFoundError("build tools/kindle_xinput.c in an app repo or set KINDLE_XINPUT_BINARY")

    def ensure_input(self):
        if self._input_ready:
            return
        binary = self._binary()
        local_hash = subprocess.run(["sha1sum", str(binary)], check=True,
                                    capture_output=True, text=True).stdout.split()[0]
        remote_hash = self.ssh("sha1sum /tmp/kindle_xinput 2>/dev/null | cut -d' ' -f1",
                               check=False).stdout.strip()
        if local_hash != remote_hash:
            subprocess.run(["scp", "-q"] + SSH_OPTIONS + [str(binary),
                           "{}:/tmp/kindle_xinput".format(self.host)], check=True)
            self.ssh("chmod +x /tmp/kindle_xinput")
        self._input_ready = True

    def gesture(self, commands):
        self.ensure_input()
        # A quoted heredoc keeps user text out of the remote shell grammar.
        if "\nKINDLE_E2E_INPUT\n" in commands:
            raise ValueError("reserved input delimiter in gesture")
        script = ("DISPLAY=:0 /tmp/kindle_xinput <<'KINDLE_E2E_INPUT'\n{}\n"
                  "KINDLE_E2E_INPUT").format(commands.rstrip())
        self.ssh(script)

    def tap(self, x, y, pause=300):
        self.gesture("tap {} {}\nsleep {}".format(int(x), int(y), int(pause)))

    def press(self, key, pause=300):
        if not key.replace("_", "").isalnum():
            raise ValueError("invalid XTEST key name")
        self.gesture("key {}\nsleep {}".format(key, int(pause)))

    def type(self, value, pause=150):
        if "\n" in value:
            raise ValueError("type accepts one line; use press Return for Enter")
        self.gesture("text {}\nsleep {}".format(value, int(pause)))


class Page:
    """Page-style facade over Device for app-specific E2E assertions."""

    def __init__(self, device):
        self.device = device

    def open(self):
        return self.device.open()

    def snapshot(self):
        return self.device.status()

    def expect(self, predicate, message="state did not match", timeout=30):
        return wait_for(self.snapshot, predicate, message, timeout)

    def tap(self, x, y, pause=300):
        self.device.tap(x, y, pause)

    def press(self, key, pause=300):
        self.device.press(key, pause)

    def type(self, value, pause=150):
        self.device.type(value, pause)

    def screenshot(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.device.screenshot())
        return path
