"""FastAPI app: bookings, walk-ins, waitlist, live floor and stats."""
import re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import db
from .allocation import CLEANING_BUFFER, allocate, suggest_slots, waitlist_etas
from .predict import estimate_duration, no_show_risk

GRACE = timedelta(minutes=15)        # late guests keep their table this long
CLEANING_TIME = timedelta(minutes=10)
OPEN_HOUR, LAST_BOOKING_HOUR = 11, 23
STATIC = Path(__file__).parent.parent / "static"

app = FastAPI(title="StarkServe", description="Smart restaurant reservations and seating")
conn = db.connect()


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


db.init(conn, now())


# ---------- helpers ----------
def P(s: str) -> datetime:
    return datetime.fromisoformat(s)


def tables() -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM restaurant_tables ORDER BY id")]


def active_reservations() -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM reservations WHERE status IN ('booked','seated') ORDER BY start")]


def busy_map(t_now: datetime, exclude_id: int | None = None) -> dict:
    """When each table is taken, cleaning time included."""
    busy: dict = {}
    for r in active_reservations():
        if r["id"] == exclude_id:
            continue
        start, end = P(r["start"]), P(r["end"])
        if r["status"] == "seated":
            start, end = min(start, t_now), max(end, t_now)  # still eating past estimate
        for tid in map(int, r["table_ids"].split(",")):
            busy.setdefault(tid, []).append((start, end + CLEANING_BUFFER))
    for t in tables():
        if t["cleaning_since"]:
            busy.setdefault(t["id"], []).append((t_now, P(t["cleaning_since"]) + CLEANING_TIME))
    return busy


def housekeeping() -> None:
    """Release no-shows after the grace period and finish old cleaning."""
    t_now = now()
    with db.lock:
        late = conn.execute("SELECT id, customer_id FROM reservations WHERE status='booked' AND start < ?",
                            (db.iso(t_now - GRACE),)).fetchall()
        for r in late:
            conn.execute("UPDATE reservations SET status='no_show' WHERE id=?", (r["id"],))
            conn.execute("UPDATE customers SET no_shows = no_shows + 1 WHERE id=?", (r["customer_id"],))
        conn.execute("UPDATE restaurant_tables SET cleaning_since=NULL WHERE cleaning_since < ?",
                     (db.iso(t_now - CLEANING_TIME),))
        conn.commit()


def get_customer(phone: str) -> dict | None:
    r = conn.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone()
    return dict(r) if r else None


def upsert_customer(name: str, phone: str) -> int:
    c = get_customer(phone)
    if c:
        return c["id"]
    return conn.execute("INSERT INTO customers (name, phone) VALUES (?,?)", (name, phone)).lastrowid


def get_reservation(rid: int) -> dict:
    r = conn.execute("SELECT * FROM reservations WHERE id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "Reservation not found")
    return dict(r)


def names_for(ids: str) -> list[str]:
    by_id = {t["id"]: t["name"] for t in tables()}
    return [by_id[int(i)] for i in ids.split(",")]


def save_reservation(name, phone, people, start, alloc, status, source, preference=None) -> dict:
    t_now = now()
    customer = get_customer(phone)
    risk, level, reasons = no_show_risk(customer, people, start, t_now, source)
    cid = upsert_customer(name, phone)
    end = start + estimate_duration(people, start)
    rid = conn.execute(
        "INSERT INTO reservations (customer_id,name,phone,people,start,end,table_ids,status,risk,"
        "risk_level,risk_reasons,preference,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cid, name, phone, people, db.iso(start), db.iso(end), ",".join(map(str, alloc["table_ids"])),
         status, risk, level, ", ".join(reasons), preference, source, db.iso(t_now)),
    ).lastrowid
    conn.commit()
    return {**get_reservation(rid), "tables": alloc["table_names"], "why": alloc["reasons"]}


# ---------- request models ----------
class Guest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=6, max_length=15, pattern=r"^\+?[0-9 ]+$")
    people: int = Field(ge=1, le=20)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name is required")
        return v


class BookingIn(Guest):
    start: datetime
    preference: str | None = None


# ---------- API ----------
@app.get("/api/floor")
def floor():
    housekeeping()
    t_now = now()
    res = active_reservations()
    out = []
    for t in tables():
        mine = [r for r in res if str(t["id"]) in r["table_ids"].split(",")]
        seated = next((r for r in mine if r["status"] == "seated"), None)
        upcoming = [r for r in mine if r["status"] == "booked"]
        nxt = upcoming[0] if upcoming else None
        if t["cleaning_since"]:
            status = "cleaning"
        elif seated:
            status = "seated"
        elif nxt and P(nxt["start"]) <= t_now:
            status = "late"
        elif nxt and P(nxt["start"]) - t_now <= timedelta(minutes=60):
            status = "soon"
        else:
            status = "free"
        out.append({**t, "status": status, "current": seated, "next": nxt})
    return {"now": db.iso(t_now), "tables": out}


@app.get("/api/reservations")
def list_reservations(day: str | None = None):
    housekeeping()
    if day is None:
        day = now().date().isoformat()
    else:
        try:
            day = datetime.strptime(day, "%Y-%m-%d").date().isoformat()
        except ValueError:
            raise HTTPException(422, "day must be YYYY-MM-DD")
    rows = conn.execute("SELECT * FROM reservations WHERE start LIKE ? ORDER BY start", (day + "%",))
    return [{**dict(r), "tables": names_for(r["table_ids"])} for r in rows]


@app.get("/api/availability")
def availability(people: int, start: datetime, preference: str | None = None):
    if not 1 <= people <= 20:
        raise HTTPException(422, "people must be 1-20")
    housekeeping()
    t_now, start = now(), start.replace(second=0, microsecond=0, tzinfo=None)
    busy = busy_map(t_now)
    alloc = allocate(people, start, estimate_duration(people, start), tables(), busy, preference)
    slots = [] if alloc else suggest_slots(people, start, estimate_duration, tables(), busy, t_now)
    return {"available": bool(alloc), "allocation": alloc,
            "duration_minutes": int(estimate_duration(people, start).total_seconds() // 60),
            "suggestions": [db.iso(s) for s in slots]}


@app.post("/api/reservations", status_code=201)
def create_reservation(b: BookingIn):
    housekeeping()
    t_now, start = now(), b.start.replace(second=0, microsecond=0, tzinfo=None)
    if start < t_now - timedelta(minutes=5):
        raise HTTPException(422, "Start time is in the past")
    if not OPEN_HOUR <= start.hour < LAST_BOOKING_HOUR:
        raise HTTPException(422, f"Bookings are taken from {OPEN_HOUR}:00 to {LAST_BOOKING_HOUR}:00")
    with db.lock:  # re-check and save together: no double booking
        busy = busy_map(t_now)
        alloc = allocate(b.people, start, estimate_duration(b.people, start), tables(), busy, b.preference)
        if not alloc:
            slots = suggest_slots(b.people, start, estimate_duration, tables(), busy, t_now)
            raise HTTPException(409, {"message": "No table free at that time",
                                      "suggestions": [db.iso(s) for s in slots]})
        return save_reservation(b.name, b.phone, b.people, start, alloc, "booked", "online", b.preference)


@app.post("/api/reservations/{rid}/checkin")
def checkin(rid: int):
    housekeeping()
    with db.lock:
        r = get_reservation(rid)
        if r["status"] != "booked":
            raise HTTPException(409, f"Cannot check in a reservation that is {r['status']}")
        t_now = now()
        ids = list(map(int, r["table_ids"].split(",")))
        busy = busy_map(t_now, exclude_id=rid)
        end = t_now + estimate_duration(r["people"], t_now) + CLEANING_BUFFER
        from .allocation import is_free
        option = [t for t in tables() if t["id"] in ids]
        if not is_free(option, t_now, end, busy):  # early guest, table still taken -> find another
            alloc = allocate(r["people"], t_now, estimate_duration(r["people"], t_now), tables(), busy)
            if not alloc:
                raise HTTPException(409, "Their table is not free yet and no other table fits")
            ids = alloc["table_ids"]
        conn.execute("UPDATE reservations SET status='seated', start=?, end=?, table_ids=? WHERE id=?",
                     (db.iso(t_now), db.iso(t_now + estimate_duration(r["people"], t_now)),
                      ",".join(map(str, ids)), rid))
        conn.commit()
    return {**get_reservation(rid), "tables": names_for(",".join(map(str, ids)))}


@app.post("/api/reservations/{rid}/checkout")
def checkout(rid: int):
    with db.lock:
        r = get_reservation(rid)
        if r["status"] != "seated":
            raise HTTPException(409, "Only seated guests can check out")
        t_now = db.iso(now())
        conn.execute("UPDATE reservations SET status='completed', end=? WHERE id=?", (t_now, rid))
        conn.execute("UPDATE customers SET visits = visits + 1 WHERE id=?", (r["customer_id"],))
        conn.execute(f"UPDATE restaurant_tables SET cleaning_since=? WHERE id IN ({r['table_ids']})", (t_now,))
        conn.commit()
    return get_reservation(rid)


@app.post("/api/reservations/{rid}/extend")
def extend(rid: int, minutes: int = 15):
    """Guests are staying longer: push their expected end time (keeps wait times honest)."""
    if not 5 <= minutes <= 120:
        raise HTTPException(422, "minutes must be 5-120")
    with db.lock:
        r = get_reservation(rid)
        if r["status"] != "seated":
            raise HTTPException(409, "Only seated guests can be extended")
        new_end = max(P(r["end"]), now()) + timedelta(minutes=minutes)
        conn.execute("UPDATE reservations SET end=? WHERE id=?", (db.iso(new_end), rid))
        conn.commit()
    return get_reservation(rid)


@app.post("/api/reservations/{rid}/cancel")
def cancel(rid: int):
    with db.lock:
        r = get_reservation(rid)
        if r["status"] != "booked":
            raise HTTPException(409, f"Cannot cancel a reservation that is {r['status']}")
        conn.execute("UPDATE reservations SET status='cancelled' WHERE id=?", (rid,))
        conn.commit()
    return get_reservation(rid)


@app.post("/api/tables/{tid}/clean-done")
def clean_done(tid: int):
    with db.lock:
        if conn.execute("UPDATE restaurant_tables SET cleaning_since=NULL WHERE id=?", (tid,)).rowcount == 0:
            raise HTTPException(404, "Table not found")
        conn.commit()
    return {"ok": True}


@app.post("/api/walkins", status_code=201)
def walkin(g: Guest):
    """Seat now if a table is free long enough, otherwise add to the waitlist."""
    housekeeping()
    t_now = now()
    with db.lock:
        alloc = allocate(g.people, t_now, estimate_duration(g.people, t_now), tables(), busy_map(t_now))
        # Fairness: don't jump the queue if someone already waiting would fit that table.
        jumps_queue = alloc and conn.execute(
            "SELECT COUNT(*) FROM waitlist WHERE status='waiting' AND people <= ?", (alloc["seats"],)
        ).fetchone()[0] > 0
        if alloc and not jumps_queue:
            r = save_reservation(g.name, g.phone, g.people, t_now, alloc, "seated", "walkin")
            return {"seated": True, "reservation": r}
        conn.execute("INSERT INTO waitlist (name, phone, people, added_at, status) VALUES (?,?,?,?,?)",
                     (g.name, g.phone, g.people, db.iso(t_now), "waiting"))
        conn.commit()
    wl = get_waitlist()
    return {"seated": False, "waitlist": wl[-1] if wl else None}


@app.get("/api/waitlist")
def get_waitlist():
    housekeeping()
    groups = [dict(r) for r in conn.execute("SELECT * FROM waitlist WHERE status='waiting' ORDER BY id")]
    return waitlist_etas(groups, estimate_duration, tables(), busy_map(now()), now())


@app.post("/api/waitlist/{wid}/seat")
def seat_from_waitlist(wid: int):
    housekeeping()
    t_now = now()
    with db.lock:
        w = conn.execute("SELECT * FROM waitlist WHERE id=? AND status='waiting'", (wid,)).fetchone()
        if not w:
            raise HTTPException(404, "Group not on the waitlist")
        alloc = allocate(w["people"], t_now, estimate_duration(w["people"], t_now), tables(), busy_map(t_now))
        if not alloc:
            raise HTTPException(409, "No table free for this group yet")
        conn.execute("UPDATE waitlist SET status='seated' WHERE id=?", (wid,))
        return save_reservation(w["name"], w["phone"], w["people"], t_now, alloc, "seated", "walkin")


@app.post("/api/waitlist/{wid}/remove")
def remove_from_waitlist(wid: int):
    with db.lock:
        if conn.execute("UPDATE waitlist SET status='left' WHERE id=? AND status='waiting'", (wid,)).rowcount == 0:
            raise HTTPException(404, "Group not on the waitlist")
        conn.commit()
    return {"ok": True}


@app.get("/api/stats")
def stats():
    housekeeping()
    t_now = now()
    day = t_now.date().isoformat() + "%"
    rows = [dict(r) for r in conn.execute("SELECT * FROM reservations WHERE start LIKE ?", (day,))]
    seats = {t["id"]: t["seats"] for t in tables()}
    count = lambda s: sum(1 for r in rows if r["status"] == s)
    seated_now = [r for r in rows if r["status"] == "seated"]
    seats_in_use = sum(seats[int(i)] for r in seated_now for i in r["table_ids"].split(","))
    people_now = sum(r["people"] for r in seated_now)
    served = [r for r in rows if r["status"] in ("seated", "completed")]
    fit_people = sum(r["people"] for r in served)
    fit_seats = sum(seats[int(i)] for r in served for i in r["table_ids"].split(","))
    finished = count("completed") + count("no_show")
    return {
        "bookings_today": len(rows),
        "seated": len(seated_now), "upcoming": count("booked"), "completed": count("completed"),
        "no_shows": count("no_show"), "cancelled": count("cancelled"),
        "no_show_rate": round(100 * count("no_show") / finished) if finished else 0,
        "occupancy": round(100 * seats_in_use / sum(seats.values())),
        "guests_now": people_now,
        "seat_fit": round(100 * fit_people / fit_seats) if fit_seats else 100,
        "waitlist": conn.execute("SELECT COUNT(*) FROM waitlist WHERE status='waiting'").fetchone()[0],
        "high_risk": [{"id": r["id"], "name": r["name"], "start": r["start"], "risk": r["risk"],
                       "reasons": r["risk_reasons"]}
                      for r in rows if r["status"] == "booked" and r["risk_level"] == "high"],
    }


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    state: dict = {}


def t12(dt: datetime) -> str:
    """12-hour time, e.g. 6:30 PM."""
    return dt.strftime("%I:%M %p").lstrip("0")


def _reply(text, state, quick=None, engine="rules", booking=None):
    return {"reply": text, "state": state, "quick_replies": quick or [], "engine": engine, "booking": booking}


@app.post("/api/chat")
def chat(body: ChatIn):
    """Booking assistant. The client keeps the conversation state and sends it back each turn."""
    from .chatbot import parse
    from .allocation import earliest_slot

    housekeeping()
    t_now = now()
    state = {k: v for k, v in body.state.items()
             if k in ("people", "date", "time", "preference", "name", "phone", "awaiting")}
    f, engine = parse(body.message, t_now.date(), state.get("awaiting"))
    intent = f.pop("intent", "book")

    if intent == "help":
        return _reply("Hi! I can book a table, check the wait for walk-ins, or cancel a booking. "
                      "Try: \"Table for 4 tomorrow at 8pm, window\".", state,
                      ["Table for 2 tonight at 8", "How long is the wait for 4?", "Cancel booking #3"], engine)

    if intent == "cancel":
        rid, phone = f.get("booking_id"), f.get("phone") or state.get("phone")
        if not rid or not phone:
            return _reply("To cancel, send your booking number and phone, e.g. \"cancel #12, 9876543210\".", state, engine=engine)
        r = conn.execute("SELECT * FROM reservations WHERE id=?", (rid,)).fetchone()
        if not r or re.sub(r"\D", "", r["phone"]) != re.sub(r"\D", "", phone):
            return _reply("I couldn't find a booking with that number and phone.", state, engine=engine)
        if r["status"] != "booked":
            return _reply(f"Booking #{rid} is already {r['status'].replace('_', '-')}.", state, engine=engine)
        cancel(rid)
        return _reply(f"Done. Booking #{rid} is cancelled. The table is free for other guests now. 🙏", state, engine=engine)

    if intent == "wait":
        people = f.get("people") or state.get("people")
        if not people:
            state["awaiting"] = "people"
            return _reply("How many people are in your group?", state, ["2", "4", "6"], engine)
        duration = estimate_duration(people, t_now)
        t, a = earliest_slot(people, duration, tables(), busy_map(t_now), t_now)
        queue = conn.execute("SELECT COUNT(*) FROM waitlist WHERE status='waiting'").fetchone()[0]
        if not a:
            msg = f"Sorry, no table for {people} in the next 4 hours."
        elif t <= t_now:
            msg = f"A table for {people} is free right now ({'+'.join(a['table_names'])}). Come in! 🙂"
        else:
            msg = f"Expected wait for {people}: about {int((t - t_now).total_seconds() // 60)} min."
        if queue:
            msg += f" ({queue} group(s) already waiting.)"
        state.pop("awaiting", None)
        return _reply(msg, state, engine=engine)

    # ---- booking flow ----
    for k in ("people", "date", "time", "preference", "name", "phone"):
        if f.get(k):
            state[k] = f[k]
    if state.get("time") and not state.get("date"):
        state["date"] = t_now.date().isoformat()

    if not state.get("people"):
        state["awaiting"] = "people"
        return _reply("Sure! How many people?", state, ["2", "4", "6"], engine)
    if not 1 <= int(state["people"]) <= 20:
        state.pop("people")
        state["awaiting"] = "people"
        return _reply("We can seat groups of 1 to 20. How many people?", state, engine=engine)
    if not state.get("time"):
        state["awaiting"] = "time"
        return _reply(f"Table for {state['people']}. What day and time?", state,
                      ["Tonight 8pm", "Tomorrow 1pm", "Tomorrow 8pm"], engine)

    start = datetime.fromisoformat(f"{state['date']}T{state['time']}")
    problem = None
    if start < t_now - timedelta(minutes=5):
        problem = "That time has already passed."
    elif not OPEN_HOUR <= start.hour < LAST_BOOKING_HOUR:
        problem = f"We take bookings from {OPEN_HOUR}:00 to {LAST_BOOKING_HOUR}:00."
    if problem:
        state.pop("time")
        state["awaiting"] = "time"
        return _reply(problem + " What time works for you?", state, engine=engine)

    busy = busy_map(t_now)
    alloc = allocate(int(state["people"]), start, estimate_duration(int(state["people"]), start),
                     tables(), busy, state.get("preference"))
    if not alloc:
        slots = suggest_slots(int(state["people"]), start, estimate_duration, tables(), busy, t_now)
        state.pop("time")
        state["awaiting"] = "time"
        if not slots:
            return _reply(f"Sorry, we're full around {t12(start)}. Try another day?", state, engine=engine)
        return _reply(f"Sorry, {t12(start)} is full for {state['people']}. These times are free:", state,
                      [t12(s) for s in slots], engine)

    when = f"{start:%a %d %b} at {t12(start)}"
    if not state.get("name"):
        state["awaiting"] = "name"
        return _reply(f"Good news: a table for {state['people']} is free {when}. What name should I book it under?",
                      state, engine=engine)
    if not state.get("phone"):
        state["awaiting"] = "phone"
        return _reply(f"Thanks {state['name']}! And your phone number?", state, engine=engine)

    try:
        r = create_reservation(BookingIn(name=state["name"], phone=state["phone"], people=int(state["people"]),
                                         start=start, preference=state.get("preference")))
    except HTTPException as e:
        state.pop("time", None)
        state["awaiting"] = "time"
        return _reply(f"Sorry, that didn't work: {e.detail if isinstance(e.detail, str) else e.detail.get('message')}. "
                      "Pick another time?", state, engine=engine)
    except ValueError:
        state.pop("phone", None)
        state["awaiting"] = "phone"
        return _reply("That phone number doesn't look right. Please send it again.", state, engine=engine)
    keep = {"name": state["name"], "phone": state["phone"]}
    return _reply(f"🎉 Booked! {r['name']}, {r['people']} people, {when}, table {'+'.join(r['tables'])}. "
                  f"Booking #{r['id']}. We'll hold your table for 15 minutes.", keep, engine=engine, booking=r)


@app.get("/api/insights")
def insights():
    """Short, actionable AI-style recommendations for the host, built from the predictions."""
    housekeeping()
    t_now = now()
    out = []
    for r in active_reservations():
        start = P(r["start"])
        if r["status"] == "booked" and start <= t_now:
            out.append({"kind": "late", "title": f"{r['name']} is late",
                        "text": f"Table {'+'.join(names_for(r['table_ids']))} is released at {t12(start + GRACE)} if they don't arrive."})
        elif r["status"] == "booked" and r["risk_level"] == "high" and start - t_now <= timedelta(hours=3):
            out.append({"kind": "risk", "title": f"High no-show risk: {r['name']} ({r['people']}p, {t12(start)})",
                        "text": f"Why: {r['risk_reasons']}. Call to confirm now; if no answer, offer the table to the waitlist."})
        elif r["status"] == "seated" and P(r["end"]) < t_now:
            out.append({"kind": "overstay", "rid": r["id"], "title": f"{r['name']} is staying longer than expected",
                        "text": f"Expected to leave at {t12(P(r['end']))}. Check the next booking on {'+'.join(names_for(r['table_ids']))}."})
    for g in get_waitlist():
        if g["ready_now"]:
            out.append({"kind": "ready", "title": f"Table ready for {g['name']} ({g['people']}p)",
                        "text": f"{'+'.join(g['tables'])} is free now. Seat them from the waitlist."})
    s = stats()
    if s["occupancy"] < 30 and not out:
        out.append({"kind": "info", "title": "Quiet right now",
                    "text": f"Only {s['occupancy']}% of seats in use. Good time to take walk-ins without waiting."})
    return out[:4]


@app.post("/api/reset")
def reset():
    with db.lock:
        db.init(conn, now(), reset=True)
    return {"ok": True}


# ---------- pages ----------
@app.get("/", include_in_schema=False)
def host_page():
    return FileResponse(STATIC / "index.html")


@app.get("/book", include_in_schema=False)
def guest_page():
    return FileResponse(STATIC / "book.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
