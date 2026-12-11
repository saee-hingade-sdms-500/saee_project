# Design: Smart Table Reservations and Seating

## 1. Problems (root cause → impact → fix)

| Who | Problem | Root cause | Business impact | Tech fix |
|---|---|---|---|---|
| Owner/Manager | No-shows, late cancels | Booking is free, no reminder | Empty table at peak = lost revenue | Reminders, no-show risk score, auto-release after 15 min |
| Owner/Manager | Underused tables | Staff pick any free table | 2 people on a 6-seater, a group of 6 waits | Best-fit allocation algorithm |
| Front desk | Double bookings | Phone + paper + WhatsApp in parallel | Angry guests, bad reviews | One shared booking system with conflict checks |
| Front desk | Walk-ins vs bookings | Can't see upcoming bookings | Walk-ins turned away while tables are empty | Seat a walk-in if the table is free until its next booking |
| Customer | Long, unclear waits | Host guesses the wait | Walk-ins leave | Wait time calculated from real table free times |
| Customer | Big groups | No table-joining plan | Group is split or refused | Joinable table pairs in the algorithm |
| Waiters | Out of sync with front desk | Status is shouted across the room | Tables stay "dirty" for longer | One-tap status (seated → cleaning → free) |
| All | Wrong dining duration | Every booking gets "2 hours" | Gaps or overlaps | Duration estimate by group size + time of day |
| Kitchen *(often missed)* | Rush when many tables sit at once | Seating isn't paced | Slow food → longer stays → chain of delays | Pace seating (future) |
| Owner *(often missed)* | No data on what happened | Paper records | Can't improve | Daily stats: utilisation, no-shows |

## 2. Ideas

| # | Idea | Solves | Tech | Complexity | MVP? |
|---|---|---|---|---|---|
| 1 | Best-fit table allocation | Wasted seats | Scoring algorithm | Medium | ✅ |
| 2 | Dining duration estimate | Wrong time blocks | Rules → ML later | Low | ✅ |
| 3 | No-show risk score | No-shows | Points score → ML later | Low | ✅ |
| 4 | Live floor map | No real-time view | HTML/CSS + polling | Medium | ✅ |
| 5 | Walk-in + waitlist with real wait time | Long waits | Schedule calculation | Medium | ✅ |
| 6 | Auto-release of no-shows (15 min) | Empty held tables | Timer check | Low | ✅ |
| 7 | Nearest alternative slots | Lost bookings when full | Slot search | Low | ✅ |
| 8 | Table joining for big groups | Big groups | Joinable pairs | Medium | ✅ (pairs) |
| 9 | Manager stats | No data | SQL aggregates | Low | ✅ |
| 10 | Reminder + confirm link | No-shows | WhatsApp/SMS API | Medium | Later |
| 11 | Deposit for high-risk bookings | No-shows | Payment API | Medium | Later |
| 12 | WhatsApp booking bot | Phone load | WhatsApp Business API + LLM | High | Later |
| 13 | Voice booking assistant | Missed calls | Speech-to-text + LLM | High | Later |
| 14 | AI chat booking | Easy booking | LLM with tool calls | Medium | Later |
| 15 | Kitchen-aware seat pacing | Kitchen rush | Load model | High | Later |
| 16 | Delay prediction (traffic/history) | Late arrivals | ML + maps API | High | Later |
| 17 | Dynamic table re-shuffle | Late changes | Re-run allocation | Medium | Later |
| 18 | Peak-hour forecast | Staffing | Time-series ML | Medium | Later |
| 19 | Smart overbooking (like airlines) | No-show losses | Risk score × capacity | High | Later |
| 20 | Table sensors / camera | Manual status taps | IoT / CV | High (hardware) | Later |

## 3. AI: rules or ML?

| Feature | Input | MVP approach | Later | ML needed now? |
|---|---|---|---|---|
| No-show prediction | Past no-shows, lead time, group size, confirmed? | Points score | Logistic regression / gradient boosting | No, no data yet |
| Cancellation prediction | Same as above | Merged with no-show risk | Classifier | No |
| Dining duration | Group size, day, time | Rule table | Regression on seated→checkout times | No |
| Table assignment | Tables, bookings, group | Scoring algorithm | Same (optimisation, not ML) | No |
| Peak hours | Booking history | Count by hour | Time-series forecast | No |
| Utilisation | Schedule | Algorithm | Same | No |
| Arrival delay | History | Fixed 15-min grace | Per-customer delay model | No |
| Waitlist | Table free times | Calculation | Same | No |
| Alternative slots | Schedule | Slot search | Same | No |
| Chat booking | Free text | Skipped | LLM + tool calls | Yes, the only real LLM case |

**Rule of thumb:** use algorithms for anything that is exact (schedules, fitting). Use ML only for guesses about people, and only once real data exists. The rules are written as separate functions so an ML model can replace them later without other changes.

## 4. Three options

| | A: Basic smart booking | **B: AI-powered (chosen, "lite")** | C: Advanced optimisation |
|---|---|---|---|
| Innovation | Low | Good | High |
| Business value | Medium | High | High |
| Complexity | Low | Medium | High |
| Dev time | Days | Weeks (MVP in hours) | Months |
| Cost | Low | Low–medium | High (data, sensors) |
| Scalability | Good | Good | Good |
| Feasibility (small restaurant) | Easy | **Best balance** | Hard |

## 5. Workflow
1. Guest picks date, time, group size (+ preference).
2. The system estimates duration and checks every table's schedule.
3. The **allocation algorithm** picks the best table (or joined pair).
4. Booking confirmed, risk score saved. *(Later: reminder message.)*
5. Guest arrives → check-in → table **seated**.
6. Not arrived after 15 min → **no-show**, table released, waitlist re-checked.
7. Walk-in → seat now if a table is free until its next booking, else **waitlist** with a calculated wait time.
8. Checkout → **cleaning** → **free** → next waitlist group is offered the table.
9. Manager dashboard shows utilisation, no-shows and risky bookings.

**Modules:** `allocation` (picks tables), `predict` (duration + risk), `bookings`, `waitlist`, `floor` (status), `stats`. All share one SQLite database through one FastAPI app.

## 6. Allocation algorithm

```
allocate(people, start, preference):
    duration = estimate_duration(people, start)
    end      = start + duration + CLEANING_BUFFER (10 min)
    candidates = []
    for each table or joinable pair:
        if capacity >= people and no booking overlaps [start, end):
            candidates.append(option)
    if candidates is empty:
        return suggest_slots(people, start)        # nearest free times ±60 min
    for each option:
        score  = empty_seats * 10                  # don't waste seats
        score += 15 if joined                      # joining is extra work
        score += 20 if it blocks a bigger group booked soon after
        score += 5  if preference not matched
    return option with the lowest score
```

**Example (10 tables):** T1–T4 = 2 seats, T5–T7 = 4, T8–T9 = 6, T10 = 8. T5+T6 can be joined.

| Request | Result | Why |
|---|---|---|
| 19:00, 2 people | T1 | 0 empty seats |
| 19:00, 4 people | T5 | 0 empty seats |
| 19:15, 3 people | T6 | 1 empty seat; better than a 6-seater |
| 19:30, 6 people | T8 | exact fit |
| 19:30, 8 people | T10 | exact fit |
| 19:20 walk-in, 4 | T7 | free, exact fit |
| 19:40 walk-in, 6 | Waitlist, ~50 min | T9 is booked at 20:00, so not long enough; T5+T6 are both free at ~20:30 |

**Conflicts:** a booking is only saved if no overlap exists (checked again on save, so two staff can't book the same slot).
**Delays:** the table is held for 15 min. After that the booking is marked no-show and the table goes to the waitlist.

## 7. Tech stack
- **Backend:** Python 3.12 + FastAPI (fast to build, auto API docs at `/docs`)
- **Database:** SQLite (built in, one file; Postgres for chains later)
- **Frontend:** plain HTML/CSS/JS served by FastAPI (no build step)
- **Real-time:** polling every few seconds (WebSockets later)
- **Notifications:** on screen for the MVP; WhatsApp/SMS (e.g. Twilio) later
- **Deploy:** one Docker container (cloud later)

**Main tables:** `restaurant_tables(id, name, seats, x, y, zone, status, join_with)`, `reservations(id, customer_id, people, start, end, table_ids, status, risk)`, `customers(id, name, phone, visits, no_shows)`, `waitlist(id, name, people, added_at, status)`.

**Main APIs:** `GET /api/tables`, `POST /api/reservations`, `GET /api/availability`, `POST /api/walkins`, `GET /api/waitlist`, `PATCH /api/tables/{id}/status`, `POST /api/reservations/{id}/checkin`, `GET /api/stats`.

## 8. Screens
- **Host (main):** floor map + side panel (upcoming bookings, waitlist, quick walk-in).
- **Guest:** booking form → confirmed table or suggested slots.
- **Waiter:** big buttons per table: seated → cleaning → free.
- **Manager:** utilisation %, no-shows, risky bookings today.

## 9. Roadmap
| Phase | Must-have | Optional |
|---|---|---|
| 1 Core booking | DB, bookings, conflict check | Customer accounts |
| 2 Allocation + seating | Algorithm, floor map, status | Drag-and-drop tables |
| 3 Waitlist + notifications | Walk-ins, wait time, auto-release | WhatsApp/SMS |
| 4 Predictions | Duration + risk rules | ML models |
| 5 Analytics | Daily stats | Peak forecasts |
| 6 Test + deploy | Tests for allocation, Docker | Cloud, multi-restaurant |

## 10. Final recommendation
- **Top problems:** no-shows, wasted seats, double bookings, walk-in waits, no live view.
- **Top features:** best-fit allocation, duration estimate, no-show risk + auto-release, waitlist with real wait time, live floor map.
- **USP:** it doesn't just take bookings. It picks the best table, predicts stays and no-shows, and quotes real wait times.
- **Saves money:** more groups served per night, fewer empty held tables.
- **Better for guests:** honest wait times, the right table, no double booking.
- **Risks:** the rules are guesses until real data exists; staff must tap status updates.
- **Future:** WhatsApp booking, ML predictions, smart overbooking, kitchen pacing, multi-branch.
