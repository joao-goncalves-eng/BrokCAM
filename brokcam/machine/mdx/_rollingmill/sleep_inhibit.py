"""Hold the OS awake while a long-running operation is in progress.

On macOS, `acquire()` spawns `caffeinate -i -w <our_pid>` and `release()`
terminates it. The `-w` form means caffeinate auto-exits if our process
dies — the OS sleep assertion is released cleanly even on a hard crash.

BrokCAM: on Windows, `acquire()` calls `SetThreadExecutionState` with
ES_CONTINUOUS | ES_SYSTEM_REQUIRED and `release()` clears it, so the PC does
not suspend in the middle of a cut job (a suspended host stops feeding NC
blocks to the mill). The call is made from whichever thread opens the cut job;
the flag is per-thread, which is fine because BrokCAM feeds the mill from a
single worker thread for the whole job.

On other platforms both calls are no-ops.

Refcounted so multiple concurrent users (e.g. a future probe sequence
overlapping a cut job) compose correctly. Module-level singleton — there is
exactly one OS-level assertion per process.
"""

import os
import subprocess
import sys
import threading
from typing import Optional

_lock = threading.Lock()
_count = 0
_proc: Optional[subprocess.Popen] = None

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _win_set(flags: int) -> None:
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(flags)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - best effort
        pass


def acquire(reason: str = "rollingmill cut job") -> None:
    """Hold the system awake. Idempotent under refcount; pair with release()."""
    global _count, _proc
    with _lock:
        _count += 1
        if _count == 1 and sys.platform == "darwin":
            try:
                _proc = subprocess.Popen(
                    ["caffeinate", "-i", "-w", str(os.getpid())],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except FileNotFoundError:
                _proc = None
        elif _count == 1 and sys.platform == "win32":
            _win_set(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)


def release() -> None:
    """Drop one acquire. When the count reaches zero, release the assertion."""
    global _count, _proc
    with _lock:
        if _count == 0:
            return
        _count -= 1
        if _count == 0 and _proc is not None:
            _proc.terminate()
            _proc = None
        if _count == 0 and sys.platform == "win32":
            _win_set(_ES_CONTINUOUS)


def is_active() -> bool:
    """True while at least one acquire is outstanding."""
    with _lock:
        return _count > 0
