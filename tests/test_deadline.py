"""The time limit of the tests: it stops a loop past it, and leaves a block that ends alone."""

from __future__ import annotations

import time

import pytest
from deadline import deadline


def _loop_for(seconds: float) -> None:
    """A loop far longer than the limit: it ends alone, so a limit that no longer works fails the test."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        pass


@pytest.mark.oracle("property")
def test_a_loop_past_the_limit_is_stopped():
    with pytest.raises(TimeoutError, match="no answer within 0.2 s"), deadline(0.2):
        _loop_for(10)


@pytest.mark.oracle("property")
def test_a_block_that_ends_in_time_is_not_interrupted():
    with deadline(0.2):
        answer = 1 + 1
    time.sleep(0.4)  # past the limit: the timer was cancelled
    assert answer == 2


@pytest.mark.oracle("property")
def test_an_error_of_the_block_is_kept():
    with pytest.raises(ZeroDivisionError), deadline(5):
        raise ZeroDivisionError("the block's own error")


@pytest.mark.oracle("property")
def test_a_keyboard_interrupt_is_not_reported_as_a_time_limit():
    with pytest.raises(KeyboardInterrupt), deadline(5):
        raise KeyboardInterrupt
