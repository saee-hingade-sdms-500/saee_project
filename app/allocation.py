"""Smart table allocation.

Picks the table (or joinable pair of tables) that fits a group with the lowest
"cost" score. Lower score = better choice. Pure functions, no database, so they
are easy to test.
"""
from datetime import datetime, timedelta

CLEANING_BUFFER = timedelta(minutes=10)
W_EMPTY_SEAT = 10      # each wasted seat
W_JOINED = 15          # joining two tables is extra work for staff
W_BIG_TABLE_PEAK = 20  # don't give a 6+ seat table to a small group at peak time
W_PREFERENCE = 5       # guest asked for a zone (window, patio...) we can't give
PEAK_HOURS = range(19, 21)

# busy = {table_id: [(start, end_including_cleaning), ...]}
Busy = dict[int, list[tuple[datetime, datetime]]]


def table_options(tables: list[dict]) -> list[list[dict]]:
    """Every single table, plus every pair of tables that can be joined."""
    by_id = {t["id"]: t for t in tables}
    options = [[t] for t in tables]
    seen = set()
    for t in tables:
        other = t.get("join_with")
        if other and other in by_id:
            key = tuple(sorted((t["id"], other)))
            if key not in seen:
                seen.add(key)
                options.append([by_id[key[0]], by_id[key[1]]])
    return options


def _overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end


def is_free(option: list[dict], start: datetime, end: datetime, busy: Busy) -> bool:
    return all(
        not _overlaps(start, end, s, e)
        for t in option for (s, e) in busy.get(t["id"], [])
    )


def score_option(option: list[dict], people: int, start: datetime,
                 preference: str | None) -> tuple[int, list[str]]:
    seats = sum(t["seats"] for t in option)
    empty = seats - people
    score, reasons = empty * W_EMPTY_SEAT, []
    reasons.append(f"{empty} empty seat(s)" if empty else "exact fit")
    if len(option) > 1:
        score += W_JOINED
        reasons.append("joins 2 tables")
    if seats >= 6 and people <= 4 and start.hour in PEAK_HOURS:
        score += W_BIG_TABLE_PEAK
        reasons.append("big table kept for big groups at peak")
    if preference and any(t["zone"] != preference for t in option):
        score += W_PREFERENCE
        reasons.append(f"not in {preference}")
    return score, reasons


def allocate(people: int, start: datetime, duration: timedelta,
             tables: list[dict], busy: Busy, preference: str | None = None) -> dict | None:
    """Best table option for this group at this time, or None if nothing fits."""
    end = start + duration + CLEANING_BUFFER
    best = None
    for option in table_options(tables):
        seats = sum(t["seats"] for t in option)
        if seats < people or not is_free(option, start, end, busy):
            continue
        score, reasons = score_option(option, people, start, preference)
        key = (score, seats, [t["id"] for t in option])
        if best is None or key < best["_key"]:
            best = {
                "_key": key,
                "table_ids": [t["id"] for t in option],
                "table_names": [t["name"] for t in option],
                "seats": seats,
                "score": score,
                "reasons": reasons,
            }
    if best:
        best.pop("_key")
    return best


def suggest_slots(people: int, start: datetime, duration_fn, tables: list[dict],
                  busy: Busy, now: datetime, limit: int = 3) -> list[datetime]:
    """Nearest other start times (within 2 hours) where the group fits."""
    found = []
    for minutes in (15, 30, 45, 60, 90, 120):
        for sign in (-1, 1):
            t = start + sign * timedelta(minutes=minutes)
            if t < now:
                continue
            if allocate(people, t, duration_fn(people, t), tables, busy):
                found.append(t)
    found = sorted(set(found), key=lambda t: (abs(t - start), t))
    return found[:limit]


def earliest_slot(people: int, duration: timedelta, tables: list[dict], busy: Busy,
                  now: datetime, horizon: timedelta = timedelta(hours=4)):
    """Earliest time from now when the group can sit. Returns (time, allocation)."""
    times = {now} | {e for spans in busy.values() for (_, e) in spans if e > now}
    for t in sorted(times):
        if t - now > horizon:
            break
        a = allocate(people, t, duration, tables, busy)
        if a:
            return t, a
    return None, None


def waitlist_etas(groups: list[dict], duration_fn, tables: list[dict], busy: Busy,
                  now: datetime) -> list[dict]:
    """Walk the waitlist in order; each group 'reserves' its future slot so the
    groups behind it get honest wait times."""
    busy = {k: list(v) for k, v in busy.items()}
    out = []
    for g in groups:
        duration = duration_fn(g["people"], now)
        t, a = earliest_slot(g["people"], duration, tables, busy, now)
        if a:
            for tid in a["table_ids"]:
                busy.setdefault(tid, []).append((t, t + duration + CLEANING_BUFFER))
        out.append({
            **g,
            "eta": t.isoformat(timespec="minutes") if t else None,
            "wait_minutes": int((t - now).total_seconds() // 60) if t else None,
            "tables": a["table_names"] if a else [],
            "ready_now": bool(t and t <= now),
        })
    return out
