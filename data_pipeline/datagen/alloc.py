"""Distribute an exact total across items in proportion to skewed weights, within per-item bounds."""
import random


def allocate(weights, total, lows, highs, rng):
    """Return ints n_i with lows<=n_i<=highs and sum == total.

    Proportional to weights (scale found by bisection), then the remainder is
    spread one unit at a time over randomly chosen items that still have room.
    """
    n = len(weights)
    if sum(lows) > total or sum(highs) < total:
        raise ValueError(f"cannot allocate {total} within bounds [{sum(lows)}, {sum(highs)}]")

    def at(scale):
        return [min(highs[i], max(lows[i], round(weights[i] * scale))) for i in range(n)]

    lo, hi = 0.0, 1.0
    while sum(at(hi)) < total and hi < 1e12:
        hi *= 2
    for _ in range(80):
        mid = (lo + hi) / 2
        if sum(at(mid)) < total:
            lo = mid
        else:
            hi = mid
    out = at(lo)
    diff = total - sum(out)
    order = list(range(n))
    rng.shuffle(order)
    step = 1 if diff > 0 else -1
    while diff != 0:
        moved = False
        for i in order:
            if diff == 0:
                break
            j = out[i] + step
            if lows[i] <= j <= highs[i]:
                out[i] = j
                diff -= step
                moved = True
        if not moved:
            raise ValueError("allocation could not converge")
    return out
