# Stark Vibe-a-thon 2026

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
| AI tools | Claude (Opus), Cursor | Analysis, design, code, testing |

## 6. How to Run
```bash
# steps to install and start
```

## 7. Screenshots / Demo
_(add screenshots here)_

## 8. How AI Tools Were Used
See [PROMPTS.md](PROMPTS.md) for the full prompt log.

## 9. Limitations and Next Steps
-
