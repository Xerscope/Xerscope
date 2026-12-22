"""A time limit for a test that would otherwise hang, on every platform the tests run on."""

from __future__ import annotations

import _thread
import contextlib
import threading


@contextlib.contextmanager
def deadline(seconds: float):
    """Raise TimeoutError in the block still running after ``seconds``.

    A timer thread interrupts the main thread as Ctrl+C does. SIGALRM would do the same, but Windows has none.
    """
    expired = threading.Event()

    def interrupt() -> None:
        expired.set()
        _thread.interrupt_main()

    timer = threading.Timer(seconds, interrupt)
    timer.start()
    try:
        yield
    except KeyboardInterrupt:
        if expired.is_set():
            raise TimeoutError(f"no answer within {seconds} s") from None
        raise  # Ctrl+C from the keyboard
    finally:
        timer.cancel()
