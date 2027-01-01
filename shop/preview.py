"""The next working day in time lapse, for nights and weekends when every machine stands still.

A copy of the shop runs ahead. It has no journal and no connector, so nothing of it can reach NABS. New orders and deliveries of
that day are missing: they need NABS.
"""
import datetime

from shop.simulation import DAY, GROUPS, MINUTE, Shop, text

STEP = 5  # minutes between two pictures


def next_shift(shop):
    """When the next working day begins and ends, never one that has begun; None if everything is closed for two weeks."""
    for days in range(15):
        day = shop.now.date() + days * DAY
        if spans := [span for group in GROUPS for span in shop.spans(group, day) if span[0] < span[1]]:
            midnight = datetime.datetime.combine(day, datetime.time())
            begins = midnight + min(start for start, _ in spans) * MINUTE
            if begins > shop.now:
                return begins, min(begins + DAY, midnight + max(end for _, end in spans) * MINUTE)
    return None


def pictures(state, show):
    """What `show` makes of the shop, every five minutes of the next working day. `state` must be a copy."""
    shop = Shop(state)
    if not (shift := next_shift(shop)):
        return []
    begins, ends = shift
    shop.advance(begins)
    found = []
    while shop.now < ends:
        shop.advance(shop.now + STEP * MINUTE)
        found.append(show(shop) | {"preview": text(begins)[:10]})
    return found
