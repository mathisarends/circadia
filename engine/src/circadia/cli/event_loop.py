import asyncio
import sys
from collections.abc import Coroutine


def run[T](job: Coroutine[object, object, T]) -> T:
    if sys.platform == "win32":
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(job)
    return asyncio.run(job)
