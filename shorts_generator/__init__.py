import os

# numpy's maths library reserves memory for one worker per core as it loads,
# and wakes them all for sums four can do. It reads this once, on import.
os.environ.setdefault("OPENBLAS_NUM_THREADS", str(min(4, os.cpu_count() or 4)))

from .pipeline import generate_shorts

__all__ = ["generate_shorts"]
