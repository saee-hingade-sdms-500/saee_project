"""API tests: main flows + edge cases. Uses a temp database and a fixed clock."""
import os
import tempfile
from datetime import datetime, timedelta

os.environ["RESTO_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest
from fastapi.testclient import TestClient

from app import main

NOW = datetime(2026, 12, 10, 18, 0)  # Thursday 18:00


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(main, "now", lambda: NOW)
    c = TestClient(main.app)
    c.post("/api/reset")
    return c


@pytest.fixture
def c(fresh):
    return fresh


def iso(dt):
    return dt.isoformat(timespec="minutes")


def guest(**kw):
    return {"name": "Test", "phone": "911111111", "people": 2, **kw}


def test_pages_load(c):
    assert c.get("/").status_code == 200 and c.get("/book").status_code == 200


def test_floor_has_18_tables_and_statuses(c):
    d = c.get("/api/floor").json()
    assert len(d["tables"]) == 18
    st = {t["name"]: t["status"] for t in d["tables"]}
    assert st["T1"] == "seated" and st["T4"] == "cleaning" and st["T6"] == "late" and st["T8"] == "soon"


def test_booking_happy_path(c):
    r = c.post("/api/reservations", json=guest(start=iso(NOW + timedelta(hours=3))))
    assert r.status_code == 201, r.text
    assert r.json()["tables"] and r.json()["status"] == "booked"


def test_no_double_booking_when_full(c):
    start = iso(NOW + timedelta(hours=3))
    made = 0
    for i in range(15):
        r = c.post("/api/reservations", json=guest(phone=f"9222222{i:02d}", people=8, start=start))
        made += r.status_code == 201
    assert made == 2  # only T10 and the joined T5+T6 can seat 8
    r = c.post("/api/reservations", json=guest(people=8, start=start))
    assert r.status_code == 409 and "suggestions" in r.json()["detail"]


@pytest.mark.parametrize("body", [
    guest(name="   "), guest(phone="abc"), guest(people=0), guest(people=50), {"name": "x"},
])
def test_bad_input_rejected(c, body):
    body.setdefault("start", iso(NOW + timedelta(hours=1)))
    assert c.post("/api/reservations", json=body).status_code == 422


def test_past_and_closed_hours_rejected(c):
    assert c.post("/api/reservations", json=guest(start=iso(NOW - timedelta(hours=1)))).status_code == 422
    assert c.post("/api/reservations", json=guest(start=iso(NOW.replace(hour=3) + timedelta(days=1)))).status_code == 422


def test_late_guest_becomes_no_show_after_grace(c, monkeypatch):
    monkeypatch.setattr(main, "now", lambda: NOW + timedelta(minutes=6))  # Vikram booked at -10 -> 16 min late
    rows = {r["name"]: r["status"] for r in c.get("/api/reservations").json()}
    assert rows["Vikram"] == "no_show"
    assert {t["name"]: t["status"] for t in c.get("/api/floor").json()["tables"]}["T6"] != "late"


def test_checkin_checkout_cleaning_cycle(c):
    res = {r["name"]: r for r in c.get("/api/reservations").json()}
    vik = res["Vikram"]
    assert c.post(f"/api/reservations/{vik['id']}/checkin").status_code == 200
    assert c.post(f"/api/reservations/{vik['id']}/checkin").status_code == 409  # twice
    assert c.post(f"/api/reservations/{vik['id']}/checkout").status_code == 200
    st = {t["name"]: t["status"] for t in c.get("/api/floor").json()["tables"]}
    assert st["T6"] == "cleaning"
    assert c.post("/api/tables/6/clean-done").status_code == 200
    assert c.post("/api/reservations/99999/checkin").status_code == 404


def test_walkin_seated_or_waitlisted(c):
    c.post("/api/waitlist/1/remove")
    r = c.post("/api/walkins", json=guest(people=2)).json()
    assert r["seated"] is True
    for i in range(5):  # first 8p groups get seated until the 8-seat options run out
        r = c.post("/api/walkins", json=guest(phone=f"93333333{i:02d}", people=8)).json()
        if not r["seated"]:
            break
    assert r["seated"] is False and r["waitlist"]["wait_minutes"] > 0


def test_walkin_does_not_jump_queue(c):
    # Neha (4p) is waiting. A new 4p walk-in must not take the free table ahead of her.
    r = c.post("/api/walkins", json=guest(people=4)).json()
    assert r["seated"] is False


def test_cancel_frees_slot_and_stats(c):
    res = {r["name"]: r for r in c.get("/api/reservations").json()}
    assert c.post(f"/api/reservations/{res['Dev']['id']}/cancel").status_code == 200
    assert c.post(f"/api/reservations/{res['Dev']['id']}/cancel").status_code == 409
    s = c.get("/api/stats").json()
    assert s["cancelled"] == 1 and s["high_risk"][0]["name"] == "Sana"


def test_availability_endpoint(c):
    a = c.get("/api/availability", params={"people": 2, "start": iso(NOW + timedelta(hours=2))}).json()
    assert a["available"] and a["duration_minutes"] == 60
    assert c.get("/api/availability", params={"people": 0, "start": iso(NOW)}).status_code == 422


def test_bookings_by_day(c):
    tomorrow = NOW + timedelta(days=1, hours=1)
    c.post("/api/reservations", json=guest(start=iso(tomorrow)))
    assert len(c.get("/api/reservations", params={"day": tomorrow.date().isoformat()}).json()) == 1
    assert c.get("/api/reservations", params={"day": "bad"}).status_code == 422


def test_tests_do_not_touch_demo_db():
    assert "test.db" in main.db.DB_PATH


def test_parallel_requests_do_not_crash(c):
    """Regression: the host page fires several requests at once; a shared DB connection crashed."""
    from concurrent.futures import ThreadPoolExecutor
    paths = ["/api/floor", "/api/stats", "/api/waitlist", "/api/reservations", "/api/insights"] * 8
    with ThreadPoolExecutor(10) as ex:
        codes = list(ex.map(lambda p: c.get(p).status_code, paths))
    assert set(codes) == {200}


def test_extend_overstay(c, monkeypatch):
    asha = {r["name"]: r for r in c.get("/api/reservations").json()}["Asha"]  # seated, due to leave soon
    monkeypatch.setattr(main, "now", lambda: NOW + timedelta(hours=1))      # now overdue
    ins = [i for i in c.get("/api/insights").json() if i["kind"] == "overstay" and i["rid"] == asha["id"]]
    assert ins
    r = c.post(f"/api/reservations/{asha['id']}/extend?minutes=15")
    assert r.status_code == 200 and r.json()["end"] == iso(NOW + timedelta(hours=1, minutes=15))
    assert not [i for i in c.get("/api/insights").json() if i.get("rid") == asha["id"]]  # warning cleared
    assert c.post(f"/api/reservations/{asha['id']}/extend?minutes=500").status_code == 422
    vik = {r["name"]: r for r in c.get("/api/reservations").json()}["Vikram"]
    assert c.post(f"/api/reservations/{vik['id']}/extend").status_code == 409  # not seated
