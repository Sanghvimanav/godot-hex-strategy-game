"""One monotonic wall-clock deadline across a fit or rehearsal."""
import math
import time


class Deadline:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds
        self.remaining()

    def remaining(self):
        seconds = self.end - time.monotonic()
        if not 0 < seconds < math.inf:
            raise TimeoutError("proposal budget exhausted")
        return seconds
