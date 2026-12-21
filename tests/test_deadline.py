"""The time limit of the tests: it stops an endless loop, and leaves a block that ends alone."""

from __future__ import annotations

import time

import pytest
from deadline import deadline


@pytest.mark.oracle("property")
def test_an_endless_loop_is_stopped():
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="no answer within 0.2 s"), deadline(0.2):
        while True:
            pass
    assert time.monotonic() - start < 10


@pytest.mark.oracle("property")
def test_a_block_that_ends_in_time_is_not_interrupted():
    with deadline(0.2):
        answer = 1 + 1
    time.sleep(0.4)  # past the limit: the timer was cancelled
    assert answer == 2


@pytest.mark.oracle("property")
def test_an_error_of_the_block_is_kept():
    with pytest.raises(ZeroDivisionError), deadline(5):
        1 / 0  # noqa: B018


@pytest.mark.oracle("property")
def test_a_keyboard_interrupt_is_not_reported_as_a_time_limit():
    with pytest.raises(KeyboardInterrupt), deadline(5):
        raise KeyboardInterrupt
