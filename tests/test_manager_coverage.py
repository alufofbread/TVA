import unittest
from unittest.mock import patch

from dashboard import manager_summary as card
from manager_reports import enrich_summary


def sample(second=40, end='2026-12-02', extra=False):
    data = dict(start=end[:7]+'-01', end=end, agency=dict(expected=3, diamonds=None),
                managers=[dict(id='m', name='Team', totals=dict(expected=3, diamonds=None, valid_days=None))])
    roster = [dict(id=x, manager_id='m') for x in ('a','b','old')]
    creators = [
        dict(id='a', active=True, reported=True, diamonds=100, hours=4, days=2,
             history=[dict(report_date='2026-12-01', diamonds=60, hours=2, days=1)]),
        dict(id='b', active=True, reported=second is not None, diamonds=second, hours=0, days=0),
        dict(id='old', active=False)]
    if extra:
        creators.append(dict(id='unmapped', active=True))
    return enrich_summary(data, roster, None, source=dict(complete_roster=True, end=end, creators=creators))


class ManagerCoverageTests(unittest.TestCase):
    def test_departure_and_confirmed_zero(self):
        data = sample(0)
        manager = data['managers'][0]
        self.assertEqual(manager['creator_count'], 2)
        self.assertEqual(manager['daily']['diamonds'], 40)
        self.assertEqual(data['daily_agency'], 40)
        self.assertEqual(manager['totals']['diamonds'], 100)
        self.assertEqual(data['agency']['diamonds'], 100)

    def test_missing_baseline_only_limits_daily(self):
        data = sample()
        manager = data['managers'][0]
        self.assertEqual(data['agency']['diamonds'], 140)
        self.assertIsNone(data['daily_agency'])
        self.assertIsNone(manager['daily']['diamonds'])
        self.assertEqual(card.display_count(None, manager['daily_coverage']), '40*')
        with patch.object(card, 'label', wraps=card.label) as labels:
            card.render_manager_summary(data)
        texts = [call.args[2] for call in labels.call_args_list]
        self.assertIn('Not set', texts)
        self.assertIn('No target', texts)
        self.assertIn('100%', texts)
        self.assertEqual(texts.count('40*'), 2)

    def test_incomplete_month(self):
        data = sample(None)
        self.assertIsNone(data['agency']['diamonds'])
        self.assertIsNone(data['managers'][0]['totals']['diamonds'])
        self.assertEqual(card.display_count(None, data['coverage']), '100*')
        self.assertEqual(card.display_count(None, {}), 'Pending')

    def test_january_reset(self):
        self.assertEqual(sample(end='2027-01-01')['daily_agency'], 140)

    def test_unmapped_active_member_prevents_reconstruction(self):
        data = sample(0, extra=True)
        self.assertIsNone(data['agency']['diamonds'])
        self.assertIsNone(data['daily_agency'])
        self.assertIsNone(data['managers'][0]['daily']['diamonds'])
