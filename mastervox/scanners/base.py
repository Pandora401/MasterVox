"""Background scanner thread base class + small subprocess helper."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import traceback

from ..models import DeviceStore

IS_WIN = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")

# Hide console windows that would flash when the GUI spawns netsh/arp/etc.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def run_cmd(args: list[str], timeout: float = 15.0) -> tuple[int, str]:
    """Run a command, return (exit code, combined output). Never raises."""
    if not shutil.which(args[0]):
        return 127, f"{args[0]}: not found"
    try:
        env = dict(os.environ, LC_ALL="C", LANG="C")  # stable English output on Linux
        p = subprocess.run(args, capture_output=True, timeout=timeout,
                           creationflags=_NO_WINDOW, env=env)
        enc = "oem" if IS_WIN else "utf-8"   # console tools print in the OEM code page
        out = p.stdout.decode(enc, "replace") + p.stderr.decode(enc, "replace")
        return p.returncode, out
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


class Scanner(threading.Thread):
    """Runs scan_once() every `interval` seconds until stopped."""
    source = "base"
    interval = 5.0

    def __init__(self, store: DeviceStore):
        super().__init__(daemon=True, name=f"scanner-{self.source}")
        self.store = store
        self._stop_evt = threading.Event()
        self.paused = False

    def run(self) -> None:
        self.setup()
        while not self._stop_evt.is_set():
            if not self.paused:
                try:
                    self.scan_once()
                except PermissionError as e:
                    self.store.set_status(self.source, "blocked", str(e))
                except Exception as e:  # keep the thread alive no matter what
                    self.store.set_status(self.source, "error", f"{type(e).__name__}: {e}")
                    if os.environ.get("MASTERVOX_DEBUG"):
                        traceback.print_exc()
            self._stop_evt.wait(self.interval)
        self.teardown()

    def setup(self) -> None:
        pass

    def teardown(self) -> None:
        pass

    def scan_once(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        self._stop_evt.set()

    @property
    def stopped(self) -> bool:
        return self._stop_evt.is_set()
