"""Chatbot tests: parser edge cases + full conversations through the API."""
from datetime import date

import pytest

from app.chatbot import parse, parse_rules
from tests.test_api import NOW, c, fresh  # noqa: F401  (reuse fixtures)

TODAY = date(2026, 12, 10)  # Thursday


@pytest.mark.parametrize("msg,expected", [
    ("table for 4 tomorrow at 8pm, window", {"people": 4, "date": "2026-12-11", "time": "20:00", "preference": "window"}),
    ("2 ppl tonight 9:30", {"people": 2, "date": "2026-12-10", "time": "21:30"}),
    ("we are six, saturday around 7", {"people": 6, "date": "2026-12-12", "time": "19:00"}),
    ("book for two on 24 dec at 1:15 pm", {"people": 2, "date": "2026-12-24", "time": "13:15"}),
    ("party of 8 friday 20:00 private room", {"people": 8, "date": "2026-12-11", "time": "20:00", "preference": "private"}),
    ("me and my wife, tomorrow lunch, outside", {"people": 2, "date": "2026-12-11", "time": "13:00", "preference": "patio"}),
    ("table for 3 at 7 my name is Priya phone 9876543210", {"people": 3, "time": "19:00", "name": "Priya", "phone": "9876543210"}),
])
def test_parse_rules(msg, expected):
    got = parse_rules(msg, TODAY)
    for k, v in expected.items():
        assert got.get(k) == v, (msg, k, got)


def test_phone_digits_not_read_as_people_or_time():
    got = parse_rules("9876543210", TODAY)
    assert got == {"phone": "9876543210"}


def test_intents():
    assert parse_rules("cancel booking #12", TODAY) == {"intent": "cancel", "booking_id": 12}
    assert parse_rules("how long is the wait for 4?", TODAY)["intent"] == "wait"
    assert parse_rules("hello", TODAY)["intent"] == "help"


def test_bare_answers_use_context():
    assert parse("Priya Shah", TODAY, "name")[0]["name"] == "Priya Shah"
    assert parse("4", TODAY, "people")[0]["people"] == 4


def test_ollama_off_by_default(monkeypatch):
    monkeypatch.delenv("USE_OLLAMA", raising=False)
    assert parse("table for 2 at 8", TODAY)[1] == "rules"


def test_ollama_failure_falls_back(monkeypatch):
    monkeypatch.setenv("USE_OLLAMA", "1")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    f, engine = parse("table for 2 at 8", TODAY)
    assert engine == "rules" and f["people"] == 2


def talk(c, *msgs):
    state, r = {}, None
    for m in msgs:
        r = c.post("/api/chat", json={"message": m, "state": state}).json()
        state = r["state"]
    return r


def test_full_booking_conversation(c):
    r = talk(c, "hi i need a table", "4", "tonight 9pm", "Priya", "9876543210")
    assert r["booking"] and r["booking"]["people"] == 4 and "Booked" in r["reply"]
    assert r["state"] == {"name": "Priya", "phone": "9876543210"}  # ready for next booking


def test_one_shot_booking(c):
    r = talk(c, "table for 2 tonight at 8:30, my name is Ravi, phone 9123456789")
    assert r["booking"] and r["booking"]["start"].endswith("20:30")


def test_full_slot_offers_alternatives(c):
    for i in range(2):  # take both 8-seat options at 21:00
        assert c.post("/api/reservations", json={"name": "X", "phone": f"90000001{i}0", "people": 8,
                                                 "start": "2026-12-10T21:00"}).status_code == 201
    r = talk(c, "party of 8 tonight 9pm")
    assert "full" in r["reply"] and r["quick_replies"]


def test_past_time_and_closed_hours(c):
    assert "passed" in talk(c, "2 people today at 10am")["reply"]
    assert "bookings from" in talk(c, "2 people tomorrow at 3am")["reply"]


def test_too_many_people(c):
    assert "1 to 20" in talk(c, "table for 45 tonight 8pm")["reply"]


def test_bad_phone_asks_again(c):
    r = talk(c, "2 people tonight 9pm", "Ana", "12345678901234567")
    assert r["state"].get("awaiting") == "phone" and not r["booking"]


def test_cancel_needs_matching_phone(c):
    r = talk(c, "table for 2 tonight at 9pm, my name is Ravi, phone 9123456789")
    rid = r["booking"]["id"]
    assert "couldn't find" in talk(c, f"cancel #{rid} 9000000000")["reply"]
    assert "cancelled" in talk(c, f"cancel #{rid} 9123456789")["reply"]
    assert "already" in talk(c, f"cancel #{rid} 9123456789")["reply"]


def test_wait_question(c):
    r = talk(c, "how long is the wait for 2?")
    assert "free right now" in r["reply"] or "wait" in r["reply"]


def test_html_in_message_is_harmless(c):
    r = c.post("/api/chat", json={"message": "<script>alert(1)</script>", "state": {}})
    assert r.status_code == 200


def test_empty_and_huge_message_rejected(c):
    assert c.post("/api/chat", json={"message": "", "state": {}}).status_code == 422
    assert c.post("/api/chat", json={"message": "x" * 600, "state": {}}).status_code == 422
