"""Rule-based predictions.

These are simple, explainable rules because a new restaurant has no history
data yet. Each function has one job, so it can be swapped for an ML model later
without changing the rest of the app.
"""
from datetime import datetime, timedelta


def estimate_duration(people: int, start: datetime) -> timedelta:
    """How long a group is expected to stay at the table."""
    if people <= 2:
        minutes = 60
    elif people <= 4:
        minutes = 75
    elif people <= 6:
        minutes = 90
    else:
        minutes = 105
    # Friday/Saturday dinners run longer.
    if start.weekday() in (4, 5) and start.hour >= 19:
        minutes += 15
    return timedelta(minutes=minutes)


def no_show_risk(customer: dict | None, people: int, start: datetime,
                 now: datetime, source: str = "online") -> tuple[int, str, list[str]]:
    """Return (score 0-100, level, reasons). Walk-ins are already here: risk 0."""
    if source == "walkin":
        return 0, "low", []
    score, reasons = 0, []
    visits = customer["visits"] if customer else 0
    no_shows = customer["no_shows"] if customer else 0

    if visits == 0 and no_shows == 0:
        score += 15
        reasons.append("new guest")
    if no_shows:
        score += min(no_shows * 25, 50)
        reasons.append(f"{no_shows} past no-show(s)")
    lead_days = (start - now).days
    if lead_days >= 7:
        score += 20
        reasons.append("booked 7+ days ahead")
    elif lead_days >= 2:
        score += 10
        reasons.append("booked 2+ days ahead")
    if people >= 6:
        score += 10
        reasons.append("big group")
    if visits >= 3 and no_shows == 0:
        score -= 15
        reasons.append("loyal guest")

    score = max(0, min(100, score))
    level = "high" if score >= 50 else "medium" if score >= 25 else "low"
    return score, level, reasons
