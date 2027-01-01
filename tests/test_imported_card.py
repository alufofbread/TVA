from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from dashboard.creator_stats import render_creator_stats, _reward_tier
from dashboard.creator_theme import text
from dashboard.report_card import imported_card
from dashboard.trends import TrendPoint
from database import Creator


class ImportedCardTests(TestCase):
    def setUp(self):
        self.creator = Creator('id','fixture',681014,81.5,22,0,187,3,1,'','','','','')

    def test_late_december_card_in_january_with_no_website(self):
        history = [dict(report_date='2026-12-29', diamonds=620000),
                   dict(report_date='2026-12-30', diamonds=681014)]
        snapshot = imported_card(self.creator, '2026-12-30', None, history)
        self.assertEqual(_reward_tier(snapshot), 5)
        self.assertEqual(snapshot['name'], 'Premier')
        self.assertEqual(snapshot['projected'], 'Elite')
        with TemporaryDirectory() as folder, patch('dashboard.creator_stats.text', wraps=text) as labels:
            render_creator_stats(self.creator, 30, Path(folder)/'card.png',
                trend_points=[TrendPoint(date(2026,12,30),61014,2,5)],
                league_context=snapshot, graph_history=history, as_of=date(2027,1,1))
            values = [c.args[2] for c in labels.call_args_list]
            for label in ['681,014','187','22','61,014','2026-12-01 - 2026-12-30',
                          '1 OF 7 REPORTED DAYS / UK','THROUGH 2026-12-30']:
                self.assertIn(label, values)
            self.assertNotIn('Pending', values)

    def test_confirmed_award_never_replaces_imported_performance(self):
        verified = dict(league=dict(name='Star'),diamonds=0,hours=0)
        report = imported_card(self.creator,'2026-12-31',verified,[])
        self.assertEqual((report['name'],report['projected']),('Star','Elite'))
        self.assertEqual((report['diamonds'],report['hours']),(681014,81.5))

    def test_january_zero_and_previous_close(self):
        self.creator.diamonds = self.creator.days = self.creator.hours = 0
        report = imported_card(self.creator,'2027-01-01',None,
                               [dict(report_date='2026-12-31', diamonds=1000000)])
        self.assertEqual(report['start'],'2027-01-01')
        self.assertEqual(report['name'],'Millionaire')
        self.assertEqual(report['diamonds'],0)
        self.assertEqual(_reward_tier(report),0)

    def test_normal_delivery_uses_report_date_even_without_synced_history(self):
        import asyncio
        from unittest.mock import Mock, AsyncMock
        import bot
        db = Mock()
        db.find_creator.return_value = self.creator
        db.get_creators.return_value = [self.creator]
        db.latest_import.return_value = {'report_date':'2026-12-30'}
        db.creator_history.return_value = [dict(report_date='2026-12-30', diamonds=681014)]
        with patch.object(bot.bot, 'database', db), patch.object(bot, 'refresh_website_avatars'), \
             patch.object(bot, 'load_creator_daily_trends', return_value=[]), \
             patch.object(bot, 'statistics_context', AsyncMock(return_value=None)) as context, \
             patch.object(bot, 'render_creator_stats') as render:
            asyncio.run(bot.render_creator_dashboard_files('id'))
            context.assert_awaited_once_with('2026-12-30')
            args = render.call_args.kwargs
            self.assertEqual(args['league_context']['end'], '2026-12-30')
            self.assertEqual(args['league_context']['diamonds'], 681014)
            self.assertEqual(args['graph_history'], db.creator_history.return_value)
