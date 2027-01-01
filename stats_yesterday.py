"""Read-only replay of an imported creator card, using London calendar dates."""
from dataclasses import fields
from datetime import date, timedelta

from dashboard.creator_stats import render_creator_stats
from dashboard.style import league_name
from dashboard.trends import TrendPoint
from database import Creator
from history import daily_points
from importer import get_tier
from report_window import uk_today


def yesterday(now=None):
    return uk_today(now) - timedelta(days=1)


def render_yesterday(db, creator_id, target, path, days=7):
    # Never read today's roster metrics into an earlier month's card.
    start = target.replace(day=1)
    history = [row for row in db.creator_history(creator_id)
               if row['report_date'] <= target.isoformat()]
    if not history or history[-1]['report_date'] < start.isoformat():
        return None
    last = history[-1]
    end = last['report_date']
    creator = Creator(**{f.name: last[f.name] for f in fields(Creator)})
    with db.connect() as conn:
        count = conn.execute(
            'SELECT count(*) FROM creator_snapshots WHERE report_date=?', (end,)
        ).fetchone()[0]
    previous = (start - timedelta(days=1)).isoformat()
    close = next((r for r in history if r['report_date'] == previous), None)
    tier = get_tier(close['diamonds']) if close else creator.tier
    performance = get_tier(creator.diamonds)
    snapshot = dict(start=start.isoformat(), end=end, tier=tier, name=league_name(tier),
                    state='confirmed' if close else 'archived',
                    source_end=previous if close else None,
                    diamonds=creator.diamonds, days=creator.days, hours=creator.hours,
                    new_followers=creator.new_followers, performance_tier=performance,
                    projected=league_name(performance))
    points = [TrendPoint(date.fromisoformat(r['report_date']), r['diamonds'],
                         r['hours'], r['new_followers']) for r in daily_points(history)
              if r['report_date'] >= start.isoformat()]
    render_creator_stats(creator, count, path, trend_points=points, league_context=snapshot,
                         graph_history=history, graph_days=days, as_of=target + timedelta(days=1))
    return date.fromisoformat(end)
