// Shared helpers (also used by book.html)
const api = async (path, opts = {}) => {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" }, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(errText(data)), { data, status: res.status });
  return data;
};
const errText = (d) => {
  const x = d && d.detail;
  if (!x) return "Something went wrong";
  if (typeof x === "string") return x;
  if (x.message) return x.message;
  if (Array.isArray(x)) return x.map((e) => `${e.loc.at(-1)}: ${e.msg}`).join(", ");
  return JSON.stringify(x);
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// 12-hour time, e.g. "6:30 PM"
const to12 = (hhmm) => { const [h, m] = hhmm.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
const hm = (iso) => (iso ? to12(iso.slice(11, 16)) : "");
const formData = (f) => {
  const d = Object.fromEntries(new FormData(f));
  d.people = Number(d.people);
  if (d.preference === "") delete d.preference;
  return d;
};
// Dates shown as day month year, e.g. "Fri, 11 Dec 2026"
const fmtDay = (isoDay) => new Date(isoDay + "T12:00").toLocaleDateString("en-GB",
  { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const fmtDateTime = (v) => (v ? `${fmtDay(v.slice(0, 10))} at ${to12(v.slice(11, 16))}` : "");
// Replace each date-time box with Day + Time dropdowns (day month year format).
// A hidden input keeps the same name/value ("YYYY-MM-DDTHH:MM"), so the rest of the code is unchanged.
const pad = (n) => String(n).padStart(2, "0");
const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
function upgradeDateTime(inp) {
  const hidden = document.createElement("input");
  hidden.type = "hidden"; hidden.name = inp.name; hidden.value = inp.value;
  const wrap = document.createElement("div");
  wrap.className = "row dtrow";
  // Day: a button showing "Fri, 11 Dec 2026" that opens the calendar; Time: 12-hour dropdown
  const timeSel = document.createElement("select");
  timeSel.setAttribute("aria-label", "Time");
  const dayBtn = document.createElement("button");
  dayBtn.type = "button"; dayBtn.style.flex = "1";
  const dayPick = document.createElement("input");
  dayPick.type = "date"; dayPick.setAttribute("aria-label", "Day");
  dayPick.min = isoDay(new Date());
  Object.assign(dayPick.style, { position: "absolute", opacity: 0, width: "1px", pointerEvents: "none" });
  const daySel = {  // small adapter so the code below can treat it like a select
    get value() { return dayPick.value; },
    set value(v) {
      dayPick.value = v;
      const today = isoDay(new Date()), tmr = isoDay(new Date(Date.now() + 864e5));
      const short = new Date(v + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
      dayBtn.textContent = "📅 " + (v === today ? "Today, " + short : v === tmr ? "Tomorrow, " + short : fmtDay(v));
    },
    options: [], add() {},
  };
  dayBtn.onclick = () => { try { dayPick.showPicker(); } catch { dayPick.focus(); } };
  dayPick.onchange = () => { if (dayPick.value) { daySel.value = dayPick.value; toHidden(); } };
  for (let h = 11; h < 23; h++) for (const m of [0, 15, 30, 45]) {
    const t = `${pad(h)}:${pad(m)}`; timeSel.add(new Option(to12(t), t));
  }
  const ensure = (sel, v) => { if (sel === timeSel && ![...sel.options].some((o) => o.value === v)) sel.add(new Option(to12(v), v)); sel.value = v; };
  const fromHidden = () => {
    if (!hidden.value) return;
    ensure(daySel, hidden.value.slice(0, 10)); ensure(timeSel, hidden.value.slice(11, 16));
  };
  function toHidden() { hidden.value = `${daySel.value}T${timeSel.value}`; }
  timeSel.onchange = toHidden;
  hidden.addEventListener("change", fromHidden);
  wrap.style.position = "relative";
  wrap.append(dayBtn, dayPick, timeSel);
  const host = inp.closest(".row") && inp.closest(".row").children.length > 1 ? inp : inp;
  host.replaceWith(hidden);
  hidden.after(wrap);
  // If the old value is outside opening hours, round to the next 15-min slot.
  if (hidden.value) {
    const [, hh, mm] = hidden.value.match(/T(\d{2}):(\d{2})/) || [];
    const mins = Math.ceil((+hh * 60 + +mm) / 15) * 15;
    hidden.value = hidden.value.slice(0, 11) + `${pad(Math.min(Math.floor(mins / 60), 22))}:${pad(mins >= 23 * 60 ? 45 : mins % 60)}`;
  }
  fromHidden(); toHidden();
}
document.addEventListener("DOMContentLoaded", () =>
  document.querySelectorAll('input[type="datetime-local"]').forEach(upgradeDateTime));
const toast = (t) => {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = t; el.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => (el.style.display = "none"), 3500);
};

// ---------- Host page ----------
if (document.getElementById("floor")) {
  let floorData = [];
  let selected = null;

  document.querySelectorAll(".tabs button").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
      ["walkin", "waitlist", "bookings", "new"].forEach((t) =>
        (document.getElementById("tab-" + t).hidden = t !== b.dataset.tab));
    }));

  const statusText = { free: "Free", soon: "Booked soon", late: "Guest late", seated: "Seated", cleaning: "Cleaning" };

  const prev = {};           // last status per table, to animate only on change
  const leaving = {};        // table id -> people count, for the "leaving" animation
  const guestDots = (n, cls) => `<div class="guests ${cls}">${'<span class="g"></span>'.repeat(Math.min(n, 8))}</div>`;

  async function loadFloor() {
    const d = await api("/api/floor");
    floorData = d.tables;
    document.getElementById("clock").textContent = "Now " + hm(d.now);
    const floor = document.getElementById("floor");
    floor.querySelectorAll(".tbl").forEach((e) => e.remove());
    for (const t of d.tables) {
      const el = document.createElement("div");
      el.className = "tbl " + t.status;
      // size in % of the floor too, so the layout scales evenly on any screen
      const w = { 2: 15, 4: 16, 6: 17, 8: 21 }[t.seats] || 15 + t.seats;
      Object.assign(el.style, { left: t.x + "%", top: `calc(${t.y}% + 12px)`, width: w + "%" });
      const who = t.current ? `${esc(t.current.name)} · ${t.current.people}p`
        : t.next ? `Next ${hm(t.next.start)} · ${esc(t.next.name)}` : "";
      const before = prev[t.id];
      let dots = "";
      if (t.status === "seated") {
        dots = guestDots(t.current.people, before && before !== "seated" ? "arrive" : "dining");
        leaving[t.id] = t.current.people;
      } else if (before === "seated" && leaving[t.id]) {
        dots = guestDots(leaving[t.id], "leave");   // play once, then forget
        delete leaving[t.id];
      }
      if (before && before !== t.status) el.classList.add("changed");
      prev[t.id] = t.status;
      el.innerHTML = `<div class="nm">${t.name} <span class="sub">${t.seats} seats</span></div>
        <div class="sub">${statusText[t.status]}</div><div class="sub">${who}</div>${dots}`;
      el.onclick = () => { selected = t.id; showTable(); };
      floor.appendChild(el);
    }
    showTable();
  }

  function showTable() {
    const t = floorData.find((x) => x.id === selected);
    const box = document.getElementById("tableInfo");
    if (!t) { box.innerHTML = ""; return; }
    let acts = "";
    if (t.current) acts += `<button class="primary small" onclick="act('/api/reservations/${t.current.id}/checkout','Checked out, table set to cleaning')">Check out</button>`;
    if (t.next && t.next.status === "booked" && !t.current) acts += `<button class="small" onclick="act('/api/reservations/${t.next.id}/checkin','Checked in')">Check in ${esc(t.next.name)}</button>`;
    if (t.status === "cleaning") acts += `<button class="small" onclick="act('/api/tables/${t.id}/clean-done','Table is free')">Cleaning done</button>`;
    box.innerHTML = `<div class="item" style="margin-top:10px"><div class="top"><b>${t.name} · ${t.seats} seats · ${t.zone === "patio" ? "outdoor" : t.zone}</b>
      <span class="badge">${statusText[t.status]}</span></div>
      <div class="meta">${t.current ? `Seated: ${esc(t.current.name)} (${t.current.people}p) since ${hm(t.current.start)}, expected to leave ~${hm(t.current.end)}` : ""}
      ${t.next ? `<br>Next booking: ${esc(t.next.name)} (${t.next.people}p) at ${hm(t.next.start)}` : ""}
      ${t.join_with ? `<br>Can be joined with T${t.join_with}` : ""}</div>
      <div class="acts">${acts}</div></div>`;
  }

  async function loadStats() {
    const s = await api("/api/stats");
    const tiles = [
      [s.occupancy + "%", "Seats in use now"], [s.guests_now, "Guests seated"],
      [s.upcoming, "Upcoming bookings"], [s.waitlist, "Waiting"],
      [s.seat_fit + "%", "Seat fit (people ÷ seats)"], [s.no_shows, `No-shows (${s.no_show_rate}%)`],
      [s.high_risk.length, "High no-show risk"],
    ];
    document.getElementById("stats").innerHTML = tiles.map(([b, l]) => `<div class="stat"><b>${b}</b><span>${l}</span></div>`).join("");
  }

  async function loadWaitlist() {
    const w = await api("/api/waitlist");
    document.getElementById("waitlist").innerHTML = w.length ? w.map((g, i) => `
      <div class="item"><div class="top"><b>#${i + 1} ${esc(g.name)} · ${g.people}p</b>
        <span class="badge ${g.ready_now ? "low" : ""}">${g.ready_now ? "Table ready" : g.wait_minutes != null ? "~" + g.wait_minutes + " min" : "No slot in 4 h"}</span></div>
        <div class="meta">Added ${hm(g.added_at)} · ${g.tables.length ? "Will get " + g.tables.join("+") + " at " + hm(g.eta) : ""}</div>
        <div class="acts"><button class="primary small" ${g.ready_now ? "" : "disabled"} onclick="act('/api/waitlist/${g.id}/seat','Seated from waitlist')">Seat now</button>
        <button class="small danger" onclick="act('/api/waitlist/${g.id}/remove','Removed')">Left</button></div></div>`).join("")
      : `<p class="muted">Nobody is waiting.</p>`;
  }

  const dayInput = document.getElementById("bookDay");
  const localToday = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  dayInput.value = localToday();
  dayInput.onchange = () => loadBookings();
  document.getElementById("bookDayBtn").onclick = () => {
    try { dayInput.showPicker(); } catch { dayInput.focus(); }
  };
  window.shiftDay = (n) => {
    const d = new Date(dayInput.value + "T12:00"); d.setDate(d.getDate() + n);
    dayInput.value = d.toISOString().slice(0, 10); loadBookings();
  };

  async function loadBookings() {
    document.getElementById("bookDayLabel").textContent =
      fmtDay(dayInput.value || localToday()) + (dayInput.value === localToday() ? " (today)" : "");
    const b = await api("/api/reservations?day=" + (dayInput.value || localToday()));
    document.getElementById("bookings").innerHTML = b.length ? b.map((r) => `
      <div class="item"><div class="top"><b>${hm(r.start)} · ${esc(r.name)} · ${r.people}p · ${r.tables.join("+")}</b>
        <span class="badge st-${r.status}">${r.status.replace("_", "-")}</span></div>
        <div class="meta">${r.source === "walkin" ? "Walk-in" : `No-show risk: <span class="badge ${r.risk_level}">${r.risk_level} ${r.risk}</span> ${esc(r.risk_reasons || "")}`}</div>
        ${r.status === "booked" ? `<div class="acts"><button class="small primary" onclick="act('/api/reservations/${r.id}/checkin','Checked in')">Check in</button>
        <button class="small danger" onclick="act('/api/reservations/${r.id}/cancel','Cancelled')">Cancel</button></div>` : ""}
        ${r.status === "seated" ? `<div class="acts"><button class="small primary" onclick="act('/api/reservations/${r.id}/checkout','Checked out')">Check out</button></div>` : ""}
      </div>`).join("") : `<p class="muted">No bookings on this day.</p>`;
  }

  async function loadInsights() {
    const list = await api("/api/insights");
    document.getElementById("insights").innerHTML = list.map((i) =>
      `<div class="insight ${i.kind}"><div class="tag">✨ AI insight</div><b>${esc(i.title)}</b><span>${esc(i.text)}</span>
        ${i.kind === "overstay" ? `<div class="acts"><button class="small primary" onclick="act('/api/reservations/${i.rid}/checkout','Checked out, table set to cleaning')">Check out</button>
        <button class="small" onclick="act('/api/reservations/${i.rid}/extend?minutes=15','Extended by 15 min')">+15 min</button></div>` : ""}</div>`).join("");
  }

  window.refresh = () => Promise.all([loadFloor(), loadStats(), loadWaitlist(), loadBookings(), loadInsights()]).catch((e) => toast(e.message));
  window.act = async (path, okText) => {
    try { await api(path, { method: "POST" }); toast(okText); } catch (e) { toast("⚠️ " + e.message); }
    refresh();
  };
  window.resetDemo = async () => { if (confirm("Reset all demo data?")) { await api("/api/reset", { method: "POST" }); selected = null; refresh(); } };

  // ---- "Simulate evening": a real guest journey through the real API ----
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const banner = (text) => {
    const b = document.getElementById("simBanner");
    b.hidden = !text; b.textContent = text || "";
  };
  window.simulate = async () => {
    const btn = document.getElementById("simBtn");
    btn.disabled = true;
    try {
      const people = [2, 3, 4, 5][Math.floor(Math.random() * 4)];
      const phone = "98" + String(Math.floor(Math.random() * 1e8)).padStart(8, "0");
      banner(`🚶 A walk-in group of ${people} arrives at the door…`);
      await sleep(1800);
      const r = await api("/api/walkins", { method: "POST", body: { name: "Demo guests", phone, people } });
      if (!r.seated) {
        banner(`⏳ No table free right now. Added to the waitlist (~${r.waitlist?.wait_minutes ?? "?"} min). The algorithm will seat them first when a table frees up.`);
        await refresh(); await sleep(4000);
        if (r.waitlist) await api(`/api/waitlist/${r.waitlist.id}/remove`, { method: "POST" });
        return;
      }
      const res = r.reservation, names = res.tables.join("+");
      selected = res.table_ids.split(",").map(Number)[0];
      banner(`🧠 Smart allocation picked ${names} (${res.why.join(", ")}). Guests are being seated…`);
      await refresh(); await sleep(3500);
      banner(`🍽️ Dining at ${names}. Expected stay: ~${Math.round((new Date(res.end) - new Date(res.start)) / 60000)} min (predicted from group size and time).`);
      await sleep(4000);
      banner(`👋 Guests pay and leave. ${names} goes to cleaning.`);
      await api(`/api/reservations/${res.id}/checkout`, { method: "POST" });
      await refresh(); await sleep(3500);
      banner(`🧽 Cleaning done. ${names} is free again, and the next group can be seated.`);
      for (const id of res.table_ids.split(",")) await api(`/api/tables/${id}/clean-done`, { method: "POST" });
      await refresh(); await sleep(3000);
    } catch (e) { toast("⚠️ " + e.message); }
    finally { banner(""); btn.disabled = false; refresh(); }
  };

  document.getElementById("walkinForm").onsubmit = async (e) => {
    e.preventDefault();
    const out = document.getElementById("walkinMsg");
    try {
      const r = await api("/api/walkins", { method: "POST", body: formData(e.target) });
      out.innerHTML = r.seated
        ? `<div class="msg ok">✅ Seat them at <b>${r.reservation.tables.join("+")}</b> (${r.reservation.why.join(", ")})</div>`
        : `<div class="msg err">⏳ No table right now. Added to waitlist: ${r.waitlist && r.waitlist.wait_minutes != null ? `about <b>${r.waitlist.wait_minutes} min</b> (${r.waitlist.tables.join("+")} at ${hm(r.waitlist.eta)})` : "no slot in the next 4 hours"}</div>`;
      e.target.reset();
    } catch (err) { out.innerHTML = `<div class="msg err">${esc(err.message)}</div>`; }
    refresh();
  };

  const startInput = document.querySelector("#bookForm [name=start]");
  const d = new Date(Date.now() + 60 * 60 * 1000 - new Date().getTimezoneOffset() * 60000);
  startInput.value = d.toISOString().slice(0, 14) + "00";

  document.getElementById("bookForm").onsubmit = async (e) => {
    e.preventDefault();
    const out = document.getElementById("bookMsg");
    try {
      const r = await api("/api/reservations", { method: "POST", body: formData(e.target) });
      out.innerHTML = `<div class="msg ok">✅ Booked <b>${r.tables.join("+")}</b> at ${hm(r.start)} (${r.why.join(", ")}).<br>No-show risk: <span class="badge ${r.risk_level}">${r.risk_level}</span> ${esc(r.risk_reasons)}</div>`;
    } catch (err) {
      const s = err.data && err.data.detail && err.data.detail.suggestions;
      out.innerHTML = `<div class="msg err">${esc(err.message)}${s && s.length ? `<br>Free instead at: ${s.map(hm).join(", ")}` : ""}</div>`;
    }
    refresh();
  };

  refresh();
  setInterval(refresh, 5000);
}
