"""Independent model requests, a few at a time, answers in the order asked.

The ranking chunks were the first stage to stop waiting on the network one
request at a time (see highlights.get_highlights). The judge, the vision pass
and the SEO writer send batches that are just as independent, and one after
another they were most of the minutes between transcription and the first
clip. This sends them the same way: the same requests, as many at once as
`config.rank_parallel()` allows (one on Ollama, which serves one at a time),
and the results come back in input order, so whatever is done with them
happens exactly as it did in a plain loop.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, List, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def in_parallel(fn: Callable[[T], R], items: Iterable[T]) -> List[R]:
    """`[fn(x) for x in items]`, with up to `rank_parallel()` calls in flight.

    The first exception any call raised is re-raised, as the loop would have.
    """
    from .config import rank_parallel

    items = list(items)
    workers = min(len(items), rank_parallel())
    if workers <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="model-batch") as ex:
        return list(ex.map(fn, items))
