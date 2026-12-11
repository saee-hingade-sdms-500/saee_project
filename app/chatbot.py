"""Booking chatbot: understands messages like "table for 4 tomorrow 8pm, window".

Default: fast rule-based parser (instant, offline, predictable).
Optional: set USE_OLLAMA=1 to let a local LLM read messy messages first; any
failure or timeout falls back to the rules. The LLM only *reads* the message;
booking still goes through our own allocation algorithm, so it can't make an
invalid booking.
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
ZONES = {"window": "window", "patio": "patio", "outside": "patio", "outdoor": "patio",
         "private": "private", "bar": "bar", "main": "main", "inside": "main", "indoor": "main"}


def _num(s: str) -> int:
    return int(s) if s.isdigit() else WORD_NUM[s]


def parse_rules(text: str, today: date) -> dict:
    t = " " + text.lower().strip() + " "
    out: dict = {}

    if re.search(r"\bcancel\b", t):
        out["intent"] = "cancel"
        m = re.search(r"#\s*(\d+)|\b(?:booking|reservation|id)\s*(?:no\.?|number)?\s*(\d+)", t)
        if m:
            out["booking_id"] = int(m.group(1) or m.group(2))
            t = t.replace(m.group(0), " ")  # so the id isn't read as part of the phone
    elif re.search(r"\b(wait|walk[- ]?in|how long|queue|right now)\b", t):
        out["intent"] = "wait"
    elif re.search(r"\b(help|hi|hello|hey)\b", t) and not re.search(r"\d|table|book", t):
        out["intent"] = "help"

    # phone first (so its digits aren't read as people/time)
    # take the whole digit run (no silent cutting); length is validated when booking
    m = re.search(r"(\+?\d[\d ]{5,}\d)", t)
    if m and len(re.sub(r"\D", "", m.group(1))) >= 7:
        out["phone"] = re.sub(r"[^\d+]", "", m.group(1))
        t = t.replace(m.group(1), " ")

    m = re.search(r"\b(?:my name is|name is|i am|i'm|im|this is|name:)\s+([a-z][a-z ]{0,30}?)(?=[,.!]|\s+(?:and|my|phone|number|\d)|\s*$)", t)
    if m:
        out["name"] = m.group(1).strip().title()

    # date
    d = None
    if re.search(r"\b(today|tonight)\b", t):
        d = today
    elif re.search(r"\b(tomorrow|tmrw|tmr|tomorow)\b", t):
        d = today + timedelta(days=1)
    elif m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        t = t.replace(m.group(0), " ")
    elif m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t):
        d = _month_day(today, MONTHS[m.group(2)], int(m.group(1)))
        t = t.replace(m.group(0), " ")
    elif m := re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", t):
        d = _month_day(today, MONTHS[m.group(1)], int(m.group(2)))
        t = t.replace(m.group(0), " ")
    else:
        for i, wd in enumerate(WEEKDAYS):
            if re.search(rf"\b{wd[:3]}(?:{wd[3:]})?\b", t):
                d = today + timedelta(days=(i - today.weekday()) % 7 or 7)
                break
    if d:
        out["date"] = d.isoformat()

    # time
    hh = mm = None
    if m := re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", t):
        hh, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    elif m := re.search(r"\b(\d{1,2})\s*(am|pm)\b", t):
        hh, mm, ap = int(m.group(1)), 0, m.group(2)
    elif m := re.search(r"\b(?:at|around|by|@)\s*(\d{1,2})\b", t):
        hh, mm, ap = int(m.group(1)), 0, None
    elif re.search(r"\bnoon\b", t):
        hh, mm, ap, m = 12, 0, None, None
    elif re.search(r"\blunch\b", t):
        hh, mm, ap, m = 13, 0, None, None
    elif re.search(r"\bdinner\b", t) and "date" in out:
        hh, mm, ap, m = 20, 0, None, None
    if hh is not None:
        if ap == "pm" and hh < 12:
            hh += 12
        elif ap == "am" and hh == 12:
            hh = 0
        elif ap is None and 1 <= hh <= 10:
            hh += 12  # "at 8" at a restaurant means 8 pm
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            out["time"] = f"{hh:02d}:{mm:02d}"
        if m:
            t = t.replace(m.group(0), " ")

    # people
    nums = r"(\d{1,2}|" + "|".join(WORD_NUM) + r")"
    if m := (re.search(rf"\b(?:table for|for|party of|group of|we are|we're)\s+{nums}\b", t)
             or re.search(rf"\b{nums}\s*(?:people|ppl|persons|person|guests|pax|of us|adults|seats)\b", t)):
        out["people"] = _num(m.group(1))
    elif re.search(r"\b(couple|two of us|me and my (?:wife|husband|partner|friend))\b", t):
        out["people"] = 2
    elif re.search(r"\b(just me|only me|myself|alone)\b", t):
        out["people"] = 1

    for word, zone in ZONES.items():
        if re.search(rf"\b{word}\b", t):
            out["preference"] = zone
            break
    return out


def _month_day(today: date, month: int, day: int) -> date | None:
    try:
        d = date(today.year, month, day)
        return d if d >= today else date(today.year + 1, month, day)
    except ValueError:
        return None


def parse_llm(text: str, today: date) -> dict:
    """Ask a local Ollama model to extract the same fields. Returns {} on any problem."""
    prompt = (
        "Extract restaurant booking details from the message. Reply ONLY with JSON using keys: "
        "intent (book|cancel|wait|help), people (int or null), date (YYYY-MM-DD or null), "
        "time (HH:MM 24h or null), preference (window|main|patio|private or null), "
        "name (string or null), phone (digits or null), booking_id (int or null). "
        f"Today is {today.isoformat()} ({WEEKDAYS[today.weekday()]}). Message: {json.dumps(text)}"
    )
    body = json.dumps({"model": os.environ.get("OLLAMA_MODEL", "qwen2.5:3b"), "prompt": prompt,
                       "stream": False, "format": "json", "options": {"temperature": 0}}).encode()
    try:
        req = urllib.request.Request(os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/generate",
                                     data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=float(os.environ.get("OLLAMA_TIMEOUT", "30"))) as r:
            raw = json.loads(json.loads(r.read())["response"])
    except Exception:
        return {}
    out = {}
    if isinstance(raw.get("people"), int) and 1 <= raw["people"] <= 50:
        out["people"] = raw["people"]
    for k, pat in (("date", r"^\d{4}-\d{2}-\d{2}$"), ("time", r"^\d{2}:\d{2}$"), ("phone", r"^\+?\d{7,15}$")):
        if isinstance(raw.get(k), str) and re.match(pat, raw[k]):
            out[k] = raw[k]
    if raw.get("preference") in ("window", "main", "patio", "private", "bar"):
        out["preference"] = raw["preference"]
    if raw.get("intent") in ("cancel", "wait", "help"):
        out["intent"] = raw["intent"]
    if isinstance(raw.get("name"), str) and 0 < len(raw["name"]) <= 40:
        out["name"] = raw["name"].strip().title()
    if isinstance(raw.get("booking_id"), int):
        out["booking_id"] = raw["booking_id"]
    return out


def parse(text: str, today: date, awaiting: str | None = None) -> tuple[dict, str]:
    """Return (fields, engine). Rules always run; the LLM (if on) fills gaps."""
    fields = parse_rules(text, today)
    engine = "rules"
    if os.environ.get("USE_OLLAMA") == "1":
        llm = parse_llm(text, today)
        if llm:
            engine = "rules+llm"
            for k, v in llm.items():
                fields.setdefault(k, v)
    # A bare reply like "Priya" when we asked for a name
    if awaiting == "name" and "name" not in fields:
        words = re.sub(r"[^A-Za-z ]", " ", text).split()
        if 1 <= len(words) <= 3:
            fields["name"] = " ".join(words).title()
    if awaiting == "people" and "people" not in fields and (m := re.fullmatch(r"\s*(\d{1,2})\s*", text)):
        fields["people"] = int(m.group(1))
    return fields, engine
