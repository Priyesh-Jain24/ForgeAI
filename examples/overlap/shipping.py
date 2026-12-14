def overlap(start: int, end: int, other_start: int, other_end: int) -> int:
    """Return shared duration, zero when intervals are disjoint."""
    return min(end, other_end) - max(start, other_start)
