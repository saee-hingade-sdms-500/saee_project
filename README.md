# StarkServe: smart restaurant reservations and seating

**Stark Vibe-a-thon 2026**

> Solo entry · 11 December 2026 · 90 minutes

## 1. Problem Statement
**Design a solution to improve restaurant table reservations and seating management.**

## 2. Problem Understanding
- **The problem in my own words:** Restaurants lose money and annoy guests because tables are booked and assigned by guesswork: wrong table sizes, no-shows holding tables, walk-ins told random wait times, and no live view of the room.
- **Who the users are:** owner/manager, receptionist (host), waiters, guests. Kitchen is affected too.
- **Key pain points:** no-shows, wasted seats, double bookings, walk-ins vs bookings, unclear waits, front desk and waiters out of sync.
- **Assumptions:** one restaurant, a fixed set of tables, no history data yet (so rules before ML), no special hardware.
- **In scope:** smart table allocation, duration + no-show predictions (rule-based), live floor map, walk-ins + waitlist, auto-release of no-shows, manager stats.
- **Out of scope (for now):** payments, real SMS/WhatsApp, ML models, multi-branch.

Full analysis: [docs/DESIGN.md](docs/DESIGN.md)

## 3. Approach and Thinking
- **Solution idea:** a smart seating system that picks the best table, predicts stays and no-shows, and quotes real wait times. Not just a booking form.
- **Core features (MVP):**
  1. Best-fit table allocation (fewest empty seats, table joining, no conflicts)
  2. Live floor map with table status (free / booked / seated / cleaning)
  3. Walk-ins + waitlist with a calculated wait time, and auto-release of no-shows
  4. Rule-based dining duration and no-show risk score
- **Nice-to-have features:** guest booking page, manager stats, AI chat booking, WhatsApp reminders.
- **Why this approach:** it fixes the biggest money problems (empty and wasted tables). I compared 3 options (basic / AI-powered / advanced) and chose "AI-powered lite": exact problems use algorithms, guesses use simple rules that ML can replace once real data exists. We don't force AI where it isn't needed.

## 4. Architecture
```
[ Host floor map ]  ┐
[ Guest booking  ]  ├─→ [ FastAPI: allocation · predict · bookings · waitlist · stats ] ─→ [ SQLite ]
[ Manager stats  ]  ┘        (pages poll every few seconds for live status)
```

## 5. Tech Stack
| Layer | Choice | Why |
|---|---|---|
| Frontend | Plain HTML/CSS/JS | No build step, served by the backend |
| Backend | Python 3.12 + FastAPI | Fast to build, auto API docs at `/docs` |
| Storage | SQLite | Built into Python, one file, no setup |
| Testing | pytest + FastAPI TestClient | 53 tests, separate throwaway database |
| AI tools | Claude (Opus), Cursor | Analysis, design, code, testing |

## 6. How to Run
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```
- Host floor view: http://localhost:8000
- Guest booking page + AI Concierge: http://localhost:8000/book
- API docs (try every endpoint): http://localhost:8000/docs
- Run tests: `.venv/bin/pytest -q` (53 tests: algorithm, API, chatbot edge cases, parallel requests)
- Optional local LLM for the chatbot: `USE_OLLAMA=1 OLLAMA_MODEL=qwen2.5:3b .venv/bin/uvicorn app.main:app`

Demo data is made up and placed around the current time, so the floor always looks live. **Reset demo** (top right) recreates it.

**Demo script (2 min):**
1. Host view: stats, AI insight cards, colour-coded floor plan of 18 tables.
2. Click **▶ Simulate a guest journey**: walk-in → smart table pick → dining → leaving → cleaning → free.
3. Walk-in tab: add a group of 8 → seated or waitlisted with a calculated wait time.
4. Guest page: book 4 people → "Recommended for you" card with the reason → confirm → it appears on the host view.
5. AI Concierge: "table for 2 tomorrow at 8pm, window" → asks name and phone → booked.

## 7. Screenshots / Demo
- **Host view:** stats, ✨ AI insight cards, live floor plan with guest animations, walk-in / waitlist / bookings tabs
- **Guest page:** two-column booking with guest stepper, calendar, time field, seating preference, recommended table card, floating AI Concierge

## Key features
| Feature | How it works |
|---|---|
| Smart table allocation | Scores every table and joinable pair: empty seats ×10, joining +15, big table at peak +20, preference miss +5. Lowest score wins. Never overlaps bookings (re-checked under a lock on save). |
| Dining duration estimate | Rules by group size (60/75/90/105 min) + 15 min for Fri/Sat dinners |
| No-show risk score | Points for past no-shows, new guest, booked far ahead, big group; loyal guests lower. Shown with reasons. |
| Auto-release | Late guests are held 15 min, then marked no-show and the table is freed |
| Walk-ins + waitlist | Seated now if a table is free until its next booking; else waitlisted. Wait times are simulated in queue order. Walk-ins can't jump the queue. |
| Alternative slots | If full, suggests the nearest free times (±2 h) |
| AI insight cards | Late guests, high-risk bookings with action, overstays (one-click Check out / +15 min), tables ready for the waitlist |
| AI Concierge chatbot | Book, check wait, cancel (phone must match). Rules by default; optional local LLM fills gaps but never books by itself. |

## 8. How AI Tools Were Used
See [PROMPTS.md](PROMPTS.md) for the full prompt log.

- **Claude Code (Opus):** problem analysis (10-phase research prompt → [docs/DESIGN.md](docs/DESIGN.md)), architecture, code, tests, debugging, UI redesign.
- **How I worked with the AI:** I asked for an analysis before code, approved every decision, and had it act as a senior engineer when planning and as a senior tester when testing.
- **AI as a tester:** the tests caught real bugs, e.g. a too-long phone number silently cut down, a booking id glued onto the phone in "cancel #12 …", and tests writing into the demo database. All were fixed.
- **AI inside the product, used honestly:** exact problems (allocation, wait times) use algorithms; guesses about people (duration, no-show) use explainable rules because no history exists yet, so they can be swapped for ML later. For the chatbot I tested a local LLM (qwen2.5:3b via Ollama): accurate, but 19–43 s per reply on my laptop, so it's an optional switch and the rules are the default.

## 9. Limitations and Next Steps
**Limitations**
- Predictions are rules, not trained models (no history data yet).
- Staff must tap status changes (no sensors).
- One restaurant, fixed table layout, no login or roles.
- No real SMS/WhatsApp reminders.

**Next steps**
1. Train no-show and duration models once real check-in/checkout data exists.
2. WhatsApp/SMS reminders with a confirm link; deposits for high-risk bookings.
3. Settings screen to edit tables, zones, cleaning time and rule weights; drag-and-drop floor editor.
4. Seating timeline (Gantt view) and reports (peak hours, utilisation, no-show trends).
5. Full React + Tailwind redesign, multi-branch support, PostgreSQL, WebSockets.
6. Claude-powered concierge when an API key is available.
7. **Overstays:** seated guests are never auto-finished (to avoid double-seating). ✅ Done: [Check out] / [+15 min] buttons on the "staying longer" insight. Next: a "Still dining?" prompt for waiters, auto-close after 2 h overdue or at closing, and training the duration model on real stay times.
8. **Known small issues from testing:** the availability API answers for past times (the UI blocks them); the same phone can book the same slot twice; a last seating at 10:45 PM may run past closing.
