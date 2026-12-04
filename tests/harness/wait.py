import asyncio
import inspect
import time


async def wait_until(check, timeout_s: float = 5.0, interval_s: float = 0.02, describe=None):
    """Wait for a condition instead of a fixed time (testing skill, rules 1 and 2).

    `check` is a plain or async function. Returns its first truthy result; fails the test
    if it is still false after `timeout_s` seconds, with `describe()` in the message if given.
    """
    deadline = time.monotonic() + timeout_s
    while True:
        result = check()
        if inspect.isawaitable(result):
            result = await result
        if result:
            return result
        if time.monotonic() >= deadline:
            detail = f": {describe()}" if describe else ""
            raise AssertionError(f"condition still false after {timeout_s} s{detail}")
        await asyncio.sleep(interval_s)
