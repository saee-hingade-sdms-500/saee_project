# Prompt Log

All prompts used during the Stark Vibe-a-thon (11 Dec 2026), in order.

**Tools used:** Claude (Opus), Cursor

| Phase | Purpose |
|---|---|
| Understanding | Analyse the problem, find users, edge cases |
| Planning | Design features, architecture, tech stack |
| Building | Generate and refine code |
| Debugging | Fix errors |
| Polish | UI, sample data, README |

---

## Prompt 1
- **Time:** 16:29
- **Tool:** Claude Code (Opus)
- **Phase:** Understanding
- **Prompt:**
```
Design a solution to improve restaurant table reservations and seating management... this is the problem statement so we first let us discuss the approach about it.. in plain lang
```
- **Result / what I changed:** Claude broke the problem down (users, pain points) and proposed an MVP: a booking page for guests plus a live floor view for staff, with automatic table assignment, walk-ins/waitlist and no-show handling. I reviewed the approach before any code.

---

## Prompt 2
- **Time:** 16:32
- **Tool:** Claude Code (Opus)
- **Phase:** Understanding + Planning
- **Prompt:** (structured 10-phase product research prompt, shortened here; asked for a short, plain-language discussion)
```
Design a solution to improve restaurant table reservations and seating management.
Act as a Senior Product Architect, Restaurant Technology Consultant, AI/ML Engineer and
Startup Innovation Strategist. Do NOT jump into coding or a basic booking app.
Phase 1: problems for owners, front desk, customers, waiters, kitchen (root cause, impact, tech fix).
Phase 2: 15-20 innovative ideas. Phase 3: AI features - is ML really needed or are rules enough?
Phase 4: compare Solution A (basic), B (AI-powered), C (advanced optimization).
Phase 5: full workflow (booking -> check-in -> waitlist -> checkout -> cleaning -> no-shows -> dashboard).
Phase 6: intelligent table allocation algorithm with pseudocode + example with 8-10 tables.
Phase 7: tech stack, schema, APIs. Phase 8: UI for customer, manager, receptionist, waiter.
Phase 9: MVP roadmap. Phase 10: top 5 problems, top 5 features, USP, risks, future.
Software-first, no expensive hardware, separate MVP from advanced features.
... go with these and let's discuss in short and plain language.
```
- **Result / what I changed:** Claude gave a short version of all 10 phases. Key decision: use simple rules and scoring where they are enough (table allocation, duration estimate, no-show risk) instead of forcing ML. Picked "Solution B-lite" as the MVP.

---

## Prompt 3
- **Time:** 16:37
- **Tool:** Claude Code (Opus)
- **Phase:** Building + Testing
- **Prompt:**
```
start (build the MVP: Python FastAPI + SQLite, allocation algorithm, rule-based predictions,
live floor map, walk-ins/waitlist, no-show auto-release; ask me before every decision)
```
- **Result / what I changed:** Backend, host floor page, guest page and 27 tests. 2 tests failed at first; the app was right and the test expectations were wrong, so the tests were fixed.

---

## Prompt 4
- **Time:** 16:44
- **Tool:** Claude Code (Opus)
- **Phase:** Planning (AI feature)
- **Prompt:**
```
can we add a chatbot? / where can i get claude api key? / is there any free tier? /
what is another option other than claude key? / check whether i have ollama downloaded?
```
- **Result / what I changed:** Compared 3 options (Claude API, local Ollama, rule-based). Claude Console had $0 credits. Ollama with qwen2.5:3b was accurate but took 19-43 s per reply on my laptop, too slow for a live demo. **Decision:** rule-based chatbot by default (instant, offline), Ollama as an optional switch (`USE_OLLAMA=1`) that falls back to rules on any failure. The AI only reads the message; booking still goes through our allocation algorithm.

---

## Prompt 5
- **Time:** 16:48
- **Tool:** Claude Code (Opus)
- **Phase:** Building + Testing
- **Prompt:**
```
1 (go with rules by default + Ollama as an optional switch)
```
- **Result / what I changed:** Built the chatbot (book, wait time, cancel, help) and 22 chatbot tests. The tests caught 2 real bugs (a too-long phone number was silently cut down; the booking number was glued onto the phone in "cancel #12 9000000000"). Both fixed. 49/49 tests pass.

---

<!-- Copy the block above for each new prompt -->

## Prompt 6
- **Time:** 17:06
- **Tool:** Claude Code (Opus)
- **Phase:** Polish (UI/UX)
- **Prompt:** (shortened)
```
Act as a world-class SaaS UI/UX designer and senior frontend developer. Design a premium UI for an
AI-powered Restaurant Reservation and Seating Optimization Platform. Forest green, warm ivory, charcoal
and muted gold palette; floor plan as the highlight; AI recommendations in contextual cards; 8 screens;
React + Tailwind + Lucide + charts. ... let us discuss this according to our project, don't make
changes until we decide.
```
- **Result / what I changed:** Discussed first. With ~20 min left, a full React rewrite with 8 screens would risk a broken demo. **Decision (option A):** keep the working app and apply the design direction: new colour tokens (forest green / ivory / charcoal / gold), Playfair Display + Inter fonts, softer cards and shadows, hover micro-interactions, a pulsing "late" table, plus a new **AI insight cards** row (late guest auto-release time, high no-show risk with reasons and action, table ready for waitlist). The full React redesign goes into "Next steps".

---

## Prompt 7
- **Time:** 17:12–17:30
- **Tool:** Claude Code (Opus)
- **Phase:** Polish
- **Prompts:**
```
why tables are so far? / there are very few tables now / add more tables / ui not proper /
say it outdoor / Animate guests arriving, getting seated, dining and leaving... can we do this? /
remove rules / cleaning is done for how much time?
```
- **Result / what I changed:** Floor plan now scales evenly (sizes in %), 18 tables / 66 seats (added bar + outdoor zones without wiping data), cache-busting so browsers load new files, "Patio" renamed "Outdoor", guest journey animations (arrive, dining glow, leave, cleaning shimmer) and a "▶ Simulate a guest journey" button that runs through the real API.

---

## Prompt 8
- **Time:** 17:31
- **Tool:** Claude Code (Opus)
- **Phase:** Polish (guest UI)
- **Prompt:** (shortened)
```
Redesign the existing SmartSeat customer booking page into a premium, modern restaurant reservation
experience: two-column layout, labeled fields, guest stepper, date picker, time slots, seating
preferences, recommended seating options, floating AI Concierge, responsive. Use existing APIs,
no fake booking data, don't break routes, test the complete booking flow.
```
- **Result / what I changed:** New two-column guest page with live "tables free now" badge, stepper, calendar + quick-day chips, preference cards, "Recommended for you" table card with reasons, confirmation card, floating AI Concierge. Full flow tested on a throwaway server (slot check → book → host sees it → concierge booking → bad phone rejected → all routes 200). Then, on my request, replaced the time-slot chips with a single time field.

---

## Prompt 9
- **Time:** 17:41–17:56
- **Tool:** Claude Code (Opus)
- **Phase:** Testing + Debugging + Polish
- **Prompts:**
```
make it neat (host form) / start with testing and tell me what is off and discuss with me /
do must fix thing / what can we do here (seated guests never finish automatically)? / build (+15 min)
```
- **Result / what I changed:**
  - Host forms got labelled fields and a tidy date/time row.
  - **Senior-tester pass:** a race test (10 parallel bookings for the last 8-seat slot → exactly 2 succeeded, no double booking) and edge cases. Found **18 crashes** in the demo log: parallel requests shared one SQLite connection and read each other's results. **Fixed** with one connection per thread (WAL mode). 150 parallel requests → 150 OK, 0 crashes. Regression test added.
  - Small issues (past-time availability in the API, duplicate bookings from the same phone, last seating past closing) were documented in the README instead of being rushed.
  - Overstays: discussed options, then built **[Check out] / [+15 min]** buttons on the "staying longer" insight card, with a new `/extend` endpoint and test. 53/53 tests pass.
  - Mistake caught: SQLite temp files (`-wal`, `-shm`) were committed once; removed and added to `.gitignore`.
