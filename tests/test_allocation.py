"""Unit tests for the allocation algorithm, using the 10-table example from docs/DESIGN.md."""
from datetime import datetime, timedelta

from app.allocation import CLEANING_BUFFER, allocate, earliest_slot, suggest_slots, waitlist_etas
from app.db import TABLES
from app.predict import estimate_duration, no_show_risk

TABLES_D = [dict(zip(["id", "name", "seats", "x", "y", "zone", "join_with"], t)) for t in TABLES]
DAY = datetime(2026, 12, 10, 0, 0)  # a Thursday (no weekend bonus)


def at(h, m=0):
    return DAY.replace(hour=h, minute=m)


def book(busy, ids, start, people):
    end = start + estimate_duration(people, start) + CLEANING_BUFFER
    for i in ids:
        busy.setdefault(i, []).append((start, end))


def go(people, start, busy, pref=None):
    return allocate(people, start, estimate_duration(people, start), TABLES_D, busy, pref)


def test_design_doc_example():
    busy = {}
    expected = [(2, at(19), ["T1"]), (4, at(19), ["T5"]), (3, at(19, 15), ["T6"]),
                (6, at(19, 30), ["T8"]), (8, at(19, 30), ["T10"]), (4, at(19, 20), ["T7"])]
    for people, start, names in expected:
        a = go(people, start, busy)
        assert a["table_names"] == names, (people, start, a)
        book(busy, a["table_ids"], start, people)


def test_smallest_fitting_table_wins():
    assert go(2, at(12), {})["table_names"] == ["T1"]
    assert go(3, at(12), {})["table_names"] == ["T5"]  # 4-seater, not a 6-seater


def test_never_double_books():
    busy = {}
    for _ in range(4):  # four 2-person groups fill T1..T4
        a = go(2, at(19), busy)
        book(busy, a["table_ids"], at(19), 2)
    a = go(2, at(19), busy)
    assert a["table_names"][0] not in {"T1", "T2", "T3", "T4"}  # moves to a bigger table
    for ids in busy.values():
        spans = sorted(ids)
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            assert e1 <= s2


def test_joins_tables_for_big_group_when_needed():
    busy = {}
    for i in (8, 9, 10):  # all 6+ seat tables taken
        busy[i] = [(at(18), at(23))]
    a = go(7, at(19), busy)
    assert a["table_names"] == ["T5", "T6"] and "joins 2 tables" in a["reasons"]


def test_full_restaurant_gives_none_and_suggestions():
    busy = {t["id"]: [(at(19), at(21))] for t in TABLES_D}
    assert go(2, at(19, 30), busy) is None
    slots = suggest_slots(2, at(19, 30), estimate_duration, TABLES_D, busy, at(17))
    assert slots and all(s <= at(18) or s >= at(21) for s in slots)


def test_group_too_big_for_any_option():
    assert go(20, at(19), {}) is None


def test_preference_is_respected_when_possible():
    assert go(2, at(12), {}, "window")["table_names"][0] in {"T1", "T2", "T3", "T4"}
    assert go(4, at(12), {}, "patio")["table_names"] == ["T17"]  # the patio 4-seater, exact fit


def test_waitlist_etas_are_sequential():
    now = at(19)
    busy = {t["id"]: [(at(18), at(19, 30))] for t in TABLES_D}  # everything frees at 19:30
    groups = [{"id": 1, "people": 8}, {"id": 2, "people": 8}]
    w = waitlist_etas(groups, estimate_duration, TABLES_D, busy, now)
    assert w[0]["wait_minutes"] == 30
    assert w[1]["wait_minutes"] == 30 and w[1]["tables"] != w[0]["tables"]  # T10 vs joined pair / T8? -> different tables


def test_earliest_slot_now_when_free():
    t, a = earliest_slot(2, timedelta(minutes=60), TABLES_D, {}, at(19))
    assert t == at(19) and a


def test_duration_rules():
    assert estimate_duration(2, at(12)) == timedelta(minutes=60)
    assert estimate_duration(4, at(12)) == timedelta(minutes=75)
    assert estimate_duration(10, at(12)) == timedelta(minutes=105)
    friday = datetime(2026, 12, 11, 20, 0)
    assert estimate_duration(2, friday) == timedelta(minutes=75)


def test_no_show_risk_rules():
    now = at(12)
    assert no_show_risk(None, 2, at(19), now, "walkin")[1] == "low"
    score, level, reasons = no_show_risk({"visits": 0, "no_shows": 2}, 8, now + timedelta(days=8), now)
    assert level == "high" and score <= 100
    assert no_show_risk({"visits": 5, "no_shows": 0}, 2, at(19), now)[0] == 0
