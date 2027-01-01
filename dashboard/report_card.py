"""Adapt the imported report to the redesigned Discord card."""
from datetime import date, timedelta

from dashboard.style import league_name
from importer import get_tier


def imported_card(creator, report_date, verified, history):
    end = date.fromisoformat(report_date)
    start = end.replace(day=1)
    previous = (start - timedelta(days=1)).isoformat()
    close = next((row for row in history if row['report_date'] == previous), None)
    award = (verified or {}).get('league') or {}
    name = award.get('name')
    tier = creator.tier
    state = 'archived'
    source = None
    if name:
        state = award.get('state') or 'confirmed'
        source = award.get('source_end')
        if league_name(tier) != name:
            # A published league rank is not a diamond tier.
            tier = None
    elif close and close.get('diamonds') is not None:
        tier = get_tier(close['diamonds'])
        name, state, source = league_name(tier), 'confirmed', previous
    else:
        name = league_name(tier) if tier else None

    performance = get_tier(creator.diamonds)
    return dict(start=start.isoformat(), end=report_date,
                diamonds=creator.diamonds, hours=creator.hours, days=creator.days,
                new_followers=creator.new_followers, performance_tier=performance,
                projected=league_name(performance), name=name, tier=tier,
                state=state, source_end=source)
