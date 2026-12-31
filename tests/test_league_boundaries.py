import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from database import Creator
from dashboard.creator_stats import render_creator_stats
from importer import get_tier
from dashboard.style import league_name
from dashboard.league_badges import badge_name


class LeagueBoundaryTests(unittest.TestCase):
    def test_goal_badges_and_performance_separate(self):
        from unittest.mock import patch
        from dashboard.league_badges import draw_badge
        from dashboard.style import text
        creator=Creator('fixture','example.creator',1000000,40,15,0,100,1,2,'ACHIEVED','','','','')
        with TemporaryDirectory() as folder:
            for tier,name in [(1,'Rising'),(2,'Star'),(3,'Premier'),(4,'Premier'),(5,'Elite'),(7,'Millionaire'),(9,'Icon')]:
                snapshot=dict(name=name,tier=tier,state='confirmed',diamonds=1000000,
                              performance_tier=7,projected='Millionaire',threshold=2500000,
                              next='Icon',percent=40,remaining=1500000,start='2026-12-01',end='2026-12-15')
                path=Path(folder)/(name+'.png')
                with patch('dashboard.creator_stats.draw_badge',wraps=draw_badge) as badge, \
                     patch('dashboard.creator_stats.text',wraps=text) as labels:
                    render_creator_stats(creator,10,path,trend_points=[],league_context=snapshot)
                    self.assertEqual([call.args[1] for call in badge.call_args_list],
                                     [name.lower(), name.lower()] +
                                     ([] if name == 'Icon' else ['icon']) + ['millionaire'])
                    boxes = [call.args[2] for call in badge.call_args_list]
                    self.assertTrue(706 <= boxes[1][0] < boxes[1][2] <= 1092)
                    if name != 'Icon':
                        self.assertTrue(1110 <= boxes[2][0] < boxes[2][2] <= 1496)
                    self.assertGreater(boxes[-1][1],249)
                    self.assertLess(badge.call_args_list[0].args[2][2], badge.call_args_list[1].args[2][0])
                    strings=[call.args[2] for call in labels.call_args_list]
                    self.assertIn('PERFORMANCE TIER 7',strings)
                    self.assertTrue(any('1,500,000 diamonds remaining' in label for label in strings))
                    self.assertGreater(path.stat().st_size,1000)
            self.assertEqual(creator.tier,1)

    def test_projection_artwork_and_missing_reports(self):
        from unittest.mock import patch
        from dashboard.league_badges import draw_badge
        creator = Creator('fixture','example.creator',5000000,40,15,0,100,1,2,'ACHIEVED','','','','')
        cases = [('Premier',0,'Rising'),('Rising',100000,'Star'),('Star',199999,'Star'),('Star',200000,'Premier'),('Premier',499999,'Premier'),
                 ('Premier',500000,'Elite'),('Elite',1000000,'Millionaire'),
                 ('Millionaire',2500000,'Icon'),('Icon',None,None),
                 ('Rising',None,None),(None,300000,'Premier'),(None,None,None)]
        with TemporaryDirectory() as folder:
            targets = ['Elite','Premier','Premier','Elite','Elite','Millionaire',
                       'Icon',None,None,'Star',None,None]
            self.assertEqual(len(cases),len(targets))
            for (current,amount,projected),rank_up in zip(cases,targets):
                with self.subTest(current=current,amount=amount), patch(
                        'dashboard.creator_stats.draw_badge',wraps=draw_badge) as badge:
                    render_creator_stats(creator,10,Path(folder)/'test.png',trend_points=[],
                        league_context=dict(name=current,diamonds=amount,projected=projected))
                    self.assertEqual([c.args[1] for c in badge.call_args_list],
                                     [n.lower() for n in (current,current,rank_up,projected) if n])

    def test_synced_metrics_do_not_mix_with_local_reports(self):
        from unittest.mock import patch
        from dashboard.style import format_hours, text
        from dashboard.trends import TrendPoint
        from datetime import date
        creator=Creator('fixture','example.creator',999999,44,18,0,987,1,2,'ACHIEVED','','','','')
        cases=[
            (dict(start='2027-01-01',end=None),['Pending','--','--','--']),
            (dict(start='2027-01-01',end='2027-01-03',diamonds=12345,hours=2.5,days=2,new_followers=765),
             ['12,345',format_hours(2.5),'2','765']),
            (dict(start='2027-01-01',end='2027-01-01',diamonds=0,hours=0,days=0,new_followers=0),
             ['0',format_hours(0),'0','0']),
        ]
        with TemporaryDirectory() as folder:
            for snapshot,expected in cases:
                with patch('dashboard.creator_stats.text',wraps=text) as labels:
                    render_creator_stats(creator,1,Path(folder)/'sync.png',league_context=snapshot,
                        local_report='2026-12-31',as_of='2027-01-04',
                        trend_points=[TrendPoint(date(2026,12,31),999999,44,987),
                                      TrendPoint(date(2027,1,4),999999,44,987)])
                    fields={c.args[1]:c.args[2] for c in labels.call_args_list}
                    self.assertEqual([fields[pos] for pos in [(44,344),(358,356),(470,356),(584,356)]],expected)
                    self.assertFalse(any(label.startswith('LOCAL ') for label in fields.values()))
                    self.assertNotIn('LATEST DAY',fields.values())

    def test_fixed_maintenance_and_moving_goal(self):
        from dashboard.creator_stats import _league_goals
        for amount, goal in [(0, ('Elite',500000)),(499999, ('Elite',500000)),
                             (500000, ('Millionaire',1000000)),(1000000, ('Icon',2500000)),
                             (2500000,None)]:
            self.assertEqual(_league_goals('Premier',amount),(('Premier',200000),goal))
        self.assertEqual(_league_goals('Icon',0),(('Icon',2500000),None))
        self.assertEqual(_league_goals(None,0),(None,None))

    @patch('importer.cache_avatar', return_value=None)
    def test_cached_award_uses_month_close_only(self, _avatar):
        from importer import import_spreadsheet
        from database import Database
        with TemporaryDirectory() as folder:
            db=Database(Path(folder)/'test.db')
            path=Path(folder)/'sample.csv'
            for day,total,tier in [('2026-08-31',350000,1),('2026-09-01',0,4),
                                   ('2026-09-20',1000000,4),('2026-10-01',100,4)]:
                path.write_text('Creator ID,Creator,Diamonds,Hours,Days,Battles,Data period\n'
                                f'alice,Alice,{total},1,1,1,{day}\n')
                import_spreadsheet(db,path,publish=False)
                self.assertEqual(db.get_creators()[0].tier,tier)

    def test_partial_range_cannot_become_final(self):
        from importer import load_creators_from_spreadsheet, ImportErrorWithContext
        with TemporaryDirectory() as folder:
            path=Path(folder)/'partial.csv'
            path.write_text('Creator ID,Creator,Diamonds,Hours,Days,Battles,Data period\n'
                            'alice,Alice,500000,30,10,1,2026-09-15 ~ 2026-09-30\n')
            with self.assertRaisesRegex(ImportErrorWithContext,'month-to-date'):
                load_creators_from_spreadsheet(path,cache_avatars=False)

    @patch('importer.cache_avatar', return_value=None)
    def test_import_missing_previous_preserves_or_starts(self, _avatar):
        from importer import import_spreadsheet
        from database import Database
        with TemporaryDirectory() as folder:
            db=Database(Path(folder)/'test.db')
            path=Path(folder)/'sample.csv'
            for day,previous in [('12','-'),('13','350000'),('14','-')]:
                path.write_text('Creator ID,Creator,Diamonds,Hours,Days,Battles,Data period,Diamonds last month\n'
                                f'alice,Alice,5000000,30,10,1,2026-09-{day},{previous}\n')
                import_spreadsheet(db,path,publish=False)
                self.assertEqual(db.get_creators()[0].tier,1 if day=='12' else 4)
                self.assertTrue(import_spreadsheet(db,path,publish=False).duplicate)

    def test_league_changes_only_at_confirmed_boundary(self):
        cases=[(0,1,'Rising'),(99999,1,'Rising'),(100000,2,'Star'),
               (199999,2,'Star'),(200000,3,'Premier'),(299999,3,'Premier'),
               (300000,4,'Premier'),(499999,4,'Premier'),
               (500000,5,'Elite'),(699999,5,'Elite'),(700000,6,'Elite'),
               (999999,6,'Elite'),(1000000,7,'Millionaire'),
               (1599999,7,'Millionaire'),(1600000,8,'Millionaire'),
               (2499999,8,'Millionaire'),(2500000,9,'Icon'),
               (4999999,9,'Icon'),(5000000,10,'Icon')]
        for diamonds,tier,name in cases:
            with self.subTest(diamonds=diamonds):
                self.assertEqual(get_tier(diamonds),tier)
                self.assertEqual(league_name(get_tier(diamonds)),name)
                self.assertEqual(badge_name(name),name.lower())
