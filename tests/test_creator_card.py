from datetime import date
from unittest import TestCase
from unittest.mock import patch, Mock

from dashboard.creator_stats import (
    MONTHLY_REWARDS, _reward_tier, _reported_days, _number, _current_reward,
)
from dashboard.style import text_width


class CardTests(TestCase):
    def test_all_three_requirements_at_every_reward_floor(self):
        for tier, row in enumerate(MONTHLY_REWARDS, 1):
            report = dict(zip(('diamonds','hours','days'), row), end='2026-12-30')
            self.assertEqual(_reward_tier(report), tier)
            for key in ('diamonds','hours','days'):
                self.assertLess(_reward_tier({**report,key:report[key]-1}), tier)
                self.assertIsNone(_reward_tier({**report,key:None}))
        self.assertIsNone(_reward_tier({**report,'end':None}))
        self.assertEqual(_reward_tier(dict(diamonds=684600,hours=87.25,days=22,end='2026-12-30')),5)

    def test_reward_card_states(self):
        with patch('dashboard.creator_stats.text') as labels, patch('dashboard.creator_stats.rounded'), patch('dashboard.creator_stats.rail'):
            for report, expected in [({},'Awaiting monthly report'),
                                     (dict(diamonds=0,hours=0,days=0),'NONE YET'),
                                     (dict(diamonds=5000000,hours=100,days=25),'TIER 10')]:
                labels.reset_mock()
                _current_reward(Mock(),dict(report,end='2026-12-30'))
                values = [c.args[2] for c in labels.call_args_list]
                self.assertIn(expected,values)
                self.assertIn('CURRENT REWARD',values)
                self.assertFalse(any('cash' in s.lower() or 'INCENTIVE' in s or 'TIER 11' in s.upper() for s in values))

    def test_current_gift_matches_each_earned_tier(self):
        from dashboard.creator_stats import _gift_image
        from dashboard.creator_theme import canvas
        for tier, (diamonds, hours, days) in enumerate(MONTHLY_REWARDS, 1):
            with self.subTest(tier=tier):
                report = dict(diamonds=diamonds,hours=hours,days=days,end='2026-12-30')
                image, draw = canvas(1540,720)
                with patch('dashboard.creator_stats._gift_image', wraps=_gift_image) as gift:
                    _current_reward(draw,report)
                    gift.assert_called_once_with(tier)
                tile = _gift_image(tier)
                self.assertGreater(max(tile.convert('L').getdata()), 150)
                self.assertLessEqual(tile.width,224)
                self.assertLessEqual(tile.height,196)
                self.assertEqual(image.getpixel((2356,874))[:3],
                                 tile.getpixel((tile.width//2,tile.height//2)))

    def test_no_unearned_gift(self):
        with patch('dashboard.creator_stats._gift_image') as gift, patch('dashboard.creator_stats.text'), patch('dashboard.creator_stats.rounded'), patch('dashboard.creator_stats.rail'):
            _current_reward(Mock(),{})
            _current_reward(Mock(),dict(diamonds=0,hours=0,days=0,end='2026-12-30'))
            gift.assert_not_called()

    def test_seven_verified_points_with_gap_and_zero(self):
        history = [dict(report_date=f'2026-12-{i:02}',diamonds=v)
                   for i,v in enumerate([10,20,30,30,None,40,50,60,70,80,90],1)]
        rows = _reported_days([],7,history,date(2026,12,10))
        self.assertEqual([r['date'].day for r in rows],[2,3,4,7,8,9,10])
        self.assertEqual(rows[2]['diamonds'],0)
        self.assertEqual(_reported_days([],3,history,date(2026,12,10)),rows[-3:])
        self.assertEqual(_reported_days([],7,[],date(2026,12,31)),[])

    def test_large_totals_fit_without_truncating_digits(self):
        for value,width,size in [('123,456,789',245,43),('721h 59m',102,19),('1,234,567',102,19)]:
            with patch('dashboard.creator_stats.text') as label:
                _number(Mock(),(0,0),value,width,size)
                self.assertEqual(label.call_args.args[2],value)
                self.assertLessEqual(text_width(value,label.call_args.args[3],True),width)

    def test_glow_stops_at_progress_and_empty_bars_stay_dark(self):
        from PIL import Image, ImageDraw
        from dashboard.creator_theme import rail
        def sample(percent):
            image = Image.new("RGB", (280,100))
            rail(ImageDraw.Draw(image),20,20,100,8,percent,accent="#73DDB5")
            return image
        self.assertEqual(sample(0).getpixel((80,36)), (0,0,0))
        half = sample(50)
        self.assertGreater(half.getpixel((80,36))[1], 0)
        self.assertEqual(half.getpixel((200,36)), (0,0,0))
        self.assertEqual(sample(125).tobytes(), sample(100).tobytes())

    def test_neon_colours_survive_thumbnail_resizing(self):
        from PIL import Image, ImageDraw
        from dashboard.creator_theme import COLORS, rail
        for colour, channel in [('green',1), ('purple',2), ('blue',2)]:
            with self.subTest(colour=colour):
                image = Image.new('RGB',(560,120))
                rail(ImageDraw.Draw(image),20,25,240,6,60,accent=COLORS[colour])
                small = image.resize((140,30),Image.Resampling.LANCZOS)
                halo = small.getpixel((40,10))
                self.assertGreater(halo[channel],40)
                self.assertLess(max(small.getpixel((110,10))),5)
                self.assertGreater(min(small.getpixel((40,14))),100)
