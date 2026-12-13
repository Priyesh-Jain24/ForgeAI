def longest_delay(scans: list[int]) -> int:
    """Return the longest consecutive run of 1s in binary tracking data."""
    longest = current = 0
    for scan in scans:
        if scan == 1:
            current += 1
        else:
            current = 0
        longest = current
    return longest
