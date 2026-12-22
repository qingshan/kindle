"""Failure-safe cleanup for live Kindle E2E scenarios."""

import shlex
from contextlib import ExitStack

from .device import APPS, Device, wait_for


class KindleFixture:
    """Restore power, foreground, and registered device changes on exit.

    Call ``preserve_file`` before changing a device file. Other app-specific
    cleanup can be registered with ``callback``. Callbacks run in reverse order,
    including when the test body raises.
    """

    def __init__(self, device, restore_foreground=True):
        self.device = device
        self.restore_foreground = restore_foreground
        self._stack = None

    def __enter__(self):
        if self._stack is not None:
            raise RuntimeError("KindleFixture is already active")
        stack = ExitStack()
        self._stack = stack
        try:
            power = self.device.ssh(
                "lipc-get-prop com.lab126.powerd preventScreenSaver").stdout.strip()
            if power not in ("0", "1"):
                raise RuntimeError("cannot save Kindle screen-saver setting")
            if self.restore_foreground:
                previous = self.device.active_app()
                supported = {app_id for app_id, unused in APPS.values()}
                supported.add("com.lab126.KPPMainApp")
                if previous not in supported:
                    raise RuntimeError("cannot restore Kindle foreground app: " + previous)
            stack.callback(self.device.prevent_sleep, power == "1")
            if self.restore_foreground:
                stack.callback(self._restore_foreground, previous)
            self.device.prevent_sleep(True)
            return self
        except BaseException:
            stack.close()
            self._stack = None
            raise

    def __exit__(self, *exc):
        stack, self._stack = self._stack, None
        if stack is None:
            raise RuntimeError("KindleFixture is not active")
        return stack.__exit__(*exc)

    def callback(self, fn, *args, **kwargs):
        if self._stack is None:
            raise RuntimeError("enter KindleFixture before registering cleanup")
        self._stack.callback(fn, *args, **kwargs)

    def preserve_file(self, path):
        """Restore a device file's bytes, owner, and mode on exit.

        A file that does not exist yet is removed on exit instead.
        """
        if not path.startswith("/") or "\n" in path or "\r" in path:
            raise ValueError("preserve_file requires an absolute device path")
        quoted = shlex.quote(path)
        probe = self.device.ssh("test -f " + quoted, check=False)
        if probe.returncode not in (0, 1):
            raise RuntimeError("cannot inspect remote file: " + path)
        if probe.returncode == 1:
            self.callback(self.device.ssh, "rm -f -- " + quoted)
            return
        metadata = self.device.ssh("stat -c '%u %g %a' " + quoted).stdout.strip().split()
        if len(metadata) != 3 or not all(item.isdigit() for item in metadata):
            raise RuntimeError("cannot save remote file metadata: " + path)
        contents = self.device.ssh("cat " + quoted, text=False).stdout
        self.callback(self._restore_file, path, contents, metadata)

    def _restore_file(self, path, contents, metadata):
        quoted = shlex.quote(path)
        uid, gid, mode = metadata
        pattern = shlex.quote(path + ".e2e.XXXXXX")
        command = ("tmp=$(mktemp {}) || exit 1; "
                   "trap 'rm -f \"$tmp\"' 0; "
                   "cat > \"$tmp\" && chown {}:{} \"$tmp\" && "
                   "chmod {} \"$tmp\" && mv -f \"$tmp\" {}").format(
                       pattern, uid, gid, mode, quoted)
        self.device.ssh(command, input=contents, text=False)

    def _restore_foreground(self, previous):
        if self.device.active_app() == previous:
            return
        if previous == "com.lab126.KPPMainApp":
            self.device.ssh("lipc-set-prop com.lab126.appmgrd startdefault 1")
            wait_for(self.device.active_app, lambda value: value == previous,
                     "Library foreground", timeout=20, interval=1)
            return
        for app, (app_id, unused_status) in APPS.items():
            if previous == app_id:
                Device(app, host=self.device.host).open()
                return
        raise RuntimeError("cannot restore unknown foreground app: " + previous)
