import json
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from database import Database
from stats_yesterday import yesterday, render_yesterday


class ReplayTests(TestCase):
    def test_london_rollover(self):
        self.assertEqual(yesterday(datetime(2027,1,1,0,5,tzinfo=timezone.utc)), date(2026,12,31))
        self.assertEqual(yesterday(datetime(2027,6,30,23,5,tzinfo=timezone.utc)), date(2027,6,30))

    def test_replay_without_changing_imports(self):
        with TemporaryDirectory() as folder:
            db = Database(Path(folder)/'sample.db')
            path = Path(folder)/'card.png'
            with db.connect() as conn:
                for i, (day, amount) in enumerate([('2026-11-30',220000),('2026-12-29',620000),
                                                   ('2026-12-30',681014),('2027-01-01',10)],1):
                    row = dict(creator_id='demo',creator_name='demo',diamonds=amount,hours=80,
                               days=22,battles=0,new_followers=100,tier=1,rank=1,incentive_status='',
                               avatar_url='',avatar_path='',join_date='',last_updated='')
                    conn.execute("INSERT INTO import_runs (id,report_date,imported_at,filename,snapshot_hash,creator_count) VALUES (?,?,?,?,?,1)",
                                 (i,day,day,'demo.csv',str(i)))
                    conn.execute("INSERT INTO creator_snapshots VALUES (?,?,?,?)",
                                 ('demo',day,i,json.dumps(row)))
            before = db.creator_history('demo')
            with patch('stats_yesterday.render_creator_stats') as render:
                self.assertEqual(render_yesterday(db,'demo',date(2026,12,31),path,3), date(2026,12,30))
                args = render.call_args
                self.assertEqual(args.args[0].diamonds,681014)
                self.assertEqual(args.args[1],1)
                self.assertEqual(args.kwargs['league_context']['name'],'Premier')
                self.assertEqual(args.kwargs['league_context']['projected'],'Elite')
                self.assertEqual(args.kwargs['graph_days'],3)
                self.assertEqual(args.kwargs['trend_points'][-1].diamonds,61014)
                self.assertEqual(args.kwargs['graph_history'][-1]['report_date'],'2026-12-30')
                self.assertIsNone(render_yesterday(db,'demo',date(2026,10,31),path))
                self.assertIsNone(render_yesterday(db,'missing',date(2026,12,31),path))
                render.assert_called_once()
            self.assertEqual(render_yesterday(db,'demo',date(2026,12,30),path),date(2026,12,30))
            self.assertTrue(path.read_bytes().startswith(b'\x89PNG'))
            self.assertEqual(before,db.creator_history('demo'))

    def test_private_discord_attachment_and_fallback_date(self):
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock
        import bot
        interaction = SimpleNamespace(response=AsyncMock(), followup=AsyncMock())
        db = Mock()
        db.get_creators.return_value = [SimpleNamespace(creator_id="demo", creator_name="demo")]
        def fake_render(database, creator_id, target, path, days):
            path.write_bytes(b"test attachment")
            return date(2026,12,30)
        with patch.object(bot.bot, "database", db), patch.object(bot, "render_yesterday", fake_render), \
             patch.object(bot, "yesterday", return_value=date(2026,12,31)):
            asyncio.run(bot.stats_yesterday_command.callback(interaction, "demo"))
        sent = interaction.followup.send.await_args
        self.assertTrue(sent.kwargs["ephemeral"])
        self.assertIn("31 Dec 2026",sent.args[0])
        self.assertIn("30 Dec 2026",sent.args[0])
        self.assertEqual(sent.kwargs["file"].filename, "stats-2026-12-30.png")
        self.assertTrue(sent.kwargs["file"].fp.closed)
