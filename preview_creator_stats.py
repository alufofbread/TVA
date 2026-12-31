"""Render a synthetic creator with a delayed daily report."""
from datetime import date
from pathlib import Path
import sys

from database import Creator
from dashboard.trends import TrendPoint
from dashboard.creator_stats import render_creator_stats

if __name__ == '__main__':
    creator = Creator('preview','aether.demo',681014,126.67,28,0,3132,1,1,'ACHIEVED','','','','')
    points = [TrendPoint(date(2026,12,i), value, 2+i%4, 30+i)
              for i,value in enumerate([12500,28000,18000,0,41900,23600,32000],24)]
    snapshot = dict(start='2026-12-01',end='2026-12-30',source_end=None,
                    name='Rising',tier=1,state='starting',diamonds=creator.diamonds,
                    days=creator.days,hours=creator.hours,new_followers=creator.new_followers,
                    performance_tier=5,projected='Elite',next='Millionaire',
                    threshold=1000000,remaining=318986,percent=68)
    path = Path(sys.argv[1] if len(sys.argv)>1 else 'previews/creator-stats-after.png')
    render_creator_stats(creator,32,path,trend_points=points,league_context=snapshot,as_of='2026-12-31')
