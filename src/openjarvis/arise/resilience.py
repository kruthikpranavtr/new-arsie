"""Keep long jobs alive through internet drops and usage limits."""

from __future__ import annotations

import re
import socket
import time
from typing import Callable, TypeVar

T = TypeVar("T")

_LIMIT = re.compile(
    r"usage limit|rate.?limit|limit reached|hit your .{0,20}limit|overloaded", re.I
)
LIMIT_WAIT_SECONDS = 30 * 60
MAX_LIMIT_WAITS = 48  # about one day


def online(timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=timeout):
            return True
    except OSError:
        return False


def keep_trying(
    call: Callable[[bool], T],
    *,
    notify: Callable[[str], None] = print,
    is_online: Callable[[], bool] = online,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call ``call(interrupted)`` until it succeeds or fails for another reason.

    ``interrupted`` is True when an earlier attempt was cut off, so the caller
    can tell the agent to check what is already done.
    """
    interrupted = False
    limit_waits = 0
    while True:
        try:
            return call(interrupted)
        except Exception as exc:
            if not is_online():
                notify("Internet illa. Vandhadhum thirumba start pannuren.")
                while not is_online():
                    sleep(15)
                notify("Internet vandhuduchu. Continue pannuren.")
            elif _LIMIT.search(str(exc)) and limit_waits < MAX_LIMIT_WAITS:
                limit_waits += 1
                notify("Usage limit mudinjirukku. 30 nimisham kazhichu try pannuren.")
                sleep(LIMIT_WAIT_SECONDS)
            else:
                raise
            interrupted = True
