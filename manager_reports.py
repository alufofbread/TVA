"""Server-only monthly manager summary, updated through the existing durable publisher."""
import asyncio
import hashlib
import json
import logging
from io import BytesIO
import discord
from dashboard.manager_summary import render_manager_summary
from datetime import date, timedelta
from automation_store import utcnow
from uuid import uuid4
from onboarding import rpc
from summary_membership import membership_at
from report_window import calendar_window
from website_statistics import context as statistics_context


def fmt(value):
    return 'Unavailable' if value is None else f'{value:,.2f}'.rstrip('0').rstrip('.') if isinstance(value,float) else f'{value:,}'


def progress(actual,target):
    if not target:return 'Target not configured'
    if actual is None:return 'Insufficient report coverage'
    return f'{actual/target*100:.1f}% | {fmt(actual)} / {fmt(target)} | {fmt(max(0,target-actual))} remaining'


def build_reports(data):
    agency=data['agency']['diamonds']
    managers=data['managers']
    pages=[]
    for offset in range(0,max(1,len(managers)),10):
        embed=discord.Embed(title='AETHER | Manager performance',description=f"Monthly report: {data['start']} to {data['end']} (UK calendar dates)\nAgency diamonds: **{fmt(agency)}**\nAgency target: {progress(agency,(data.get('agency_targets') or {}).get('diamonds'))}\nAgency coverage: {data['agency']['reported']}/{data['agency']['expected']}",color=0x7764FF)
        for manager in managers[offset:offset+10]:
            diamonds=manager['totals']['diamonds']
            share='Unavailable' if agency is None or not agency or diamonds is None else f'{diamonds/agency*100:.1f}%'
            target=(manager.get('targets') or {}).get('diamonds')
            embed.add_field(name=manager['name'][:256],value=f"Team diamonds: **{fmt(diamonds)}**\nAgency contribution: {share}\nTarget: {progress(diamonds,target)}\nCoverage: {manager['totals']['reported']}/{manager['totals']['expected']}",inline=False)
        pages.append(embed)
    return pages


def enrich_summary(data, roster, database, membership=None, source=None):
    """Combine creators by their verified manager; daily figures require adjacent snapshots."""
    data = json.loads(json.dumps(data))
    cutoff = date.fromisoformat(data['end'])
    daily_date = cutoff.isoformat()
    data['daily_date'] = daily_date
    membership = membership or {}
    if source and source.get('end', daily_date) != daily_date:
        raise ValueError('Manager summary and statistics dates differ')
    active_ids = None
    aligned = False
    if source and source.get('complete_roster'):
        active_ids={row['id'] for row in source['creators'] if row.get('active',row.get('reported'))}
        roster=[member for member in roster if member['id'] in active_ids]
        aligned = (len(roster) == len(active_ids) == len({m['id'] for m in roster})
                   and len(source['creators']) == len({r['id'] for r in source['creators']}))
        if not aligned:
            # Unmatched active creators cannot be safely assigned to a team.
            roster = list({m['id']: m for m in roster}.values())
    authoritative={row['id']:row for row in source['creators']} if source else {}
    def history_for(member):
        if not source:
            return database.creator_history(member['id'])
        row = authoritative.get(member['id'], {})
        history = row.get('history') or []
        if row.get('reported') is False:
            return [item for item in history if item['report_date'] != daily_date]
        if row.get('reported') and source.get('end') == daily_date and not any(
                item['report_date'] == daily_date for item in history):
            return [*history, dict(row, report_date=daily_date)]
        return history
    resolved = {}
    for member in roster:
        status = membership.get(member.get('handle', '').lower().lstrip('@'), {})
        departed = status.get('active') is False and status['observed_on'] <= daily_date
        history = history_for(member)
        current = next((row for row in history if row['report_date'] == daily_date), None)
        if departed:
            # Freeze the last verified MTD snapshot in this month, never add
            # cumulative snapshots together or carry last month's earnings.
            candidates = [row for row in history if data['start'] <= row['report_date'] <= status['observed_on']]
            current = max(candidates, key=lambda row: row['report_date'], default=None)
            if status['observed_on'] < data['start']:
                current = dict(diamonds=0, hours=0, days=0)
        resolved[member['id']] = (current, departed, history, status)
    has_departures = any(row[1] for row in resolved.values())
    def totals_for(members):
        rows = [resolved[member['id']][0] for member in members]
        result = dict(expected=len(rows), reported=sum(row is not None for row in rows))
        for source, target in [('diamonds', 'diamonds'), ('hours', 'live_hours'), ('days', 'valid_days')]:
            result[target] = sum(row[source] for row in rows) if all(row is not None and row.get(source) is not None for row in rows) else None
        return result
    if has_departures and not source:
        data['agency'] = totals_for(roster)
    def coverage(members):
        rows = []
        for member in members:
            current = resolved[member['id']][0] or {}
            row = authoritative.get(member['id'], {})
            rows.append({**current, **row} if row.get('reported') is not False else {})
        return {key:dict(known_total=sum(row[key] for row in rows if row.get(key) is not None),
            reported=sum(row.get(key) is not None for row in rows),expected=len(rows),
            missing_creator_ids=[member['id'] for member,row in zip(members,rows) if row.get(key) is None])
            for key in ('diamonds','hours','days')}
    data['coverage']=coverage(roster)
    def restore(totals, counts, matched):
        # Only fill holes from a fully matched, authoritative roster.
        for key, field in [('diamonds', 'diamonds'), ('days', 'valid_days')]:
            info = counts[key]
            if (matched and info['expected'] and info['reported'] == info['expected']
                    and totals.get(field) is None):
                totals[field] = info['known_total']

    def daily_counts(values, expected):
        known = [value for value in values if value is not None]
        return dict(known_total=sum(known), reported=len(known), expected=expected)

    expected_agency = len(active_ids) if active_ids is not None else data['agency'].get('expected', len(roster))
    for info in data['coverage'].values():
        info['expected'] = max(info['expected'], expected_agency)
    restore(data['agency'], data['coverage'], aligned)
    agency_days = [0 if departed and status['observed_on'] < daily_date else
                   calendar_window(history, 3, end=cutoff)[-1]['diamonds']
                   for _, departed, history, status in resolved.values()]
    data['daily_coverage'] = {'diamonds': daily_counts(agency_days, expected_agency)}
    data['daily_agency'] = (sum(agency_days) if agency_days and (active_ids is None or aligned) and len(agency_days) == len(roster) == expected_agency
                            and all(value is not None for value in agency_days) else None)
    assigned = aligned and all(m.get('manager_id') and
        str(authoritative[m['id']].get('manager_id', m['manager_id'])) == str(m['manager_id']) for m in roster)
    for manager in data['managers']:
        keys = {str(manager.get(key, '')).lower().lstrip('@') for key in ('id', 'account_id', 'username', 'name')}
        keys.discard('')
        members = [member for member in roster if (str(member.get('manager_id'))==str(manager['id']) if manager.get('id') else keys.intersection(
            {str(member.get('manager_id', '')).lower(), str(member.get('manager', '')).lower().lstrip('@')}))]
        matched = assigned and bool(manager.get('id'))
        expected = len(members) if matched else manager['totals']['expected']
        manager['creator_count'] = sum(not resolved[member['id']][1] for member in members) if members else expected
        if has_departures and members and not source:
            manager['totals'] = totals_for(members)
        manager['coverage']=coverage(members)
        restore(manager['totals'], manager['coverage'], matched)
        daily = []
        month_days = []
        for member in members:
            current, departed, history, status = resolved[member['id']]
            if current:
                month_days.append(current.get('days'))
            if departed and status['observed_on'] < daily_date:
                daily.append(dict(diamonds=0, hours=0, days=0))
                continue
            if departed and current and current.get('report_date') != daily_date:
                continue
            if not current:
                continue
            # Use the same conflict, correction and month-reset rules as the agency.
            daily.append({key: calendar_window(history, 3, end=cutoff, metric=key)[-1]['diamonds']
                          for key in ('diamonds', 'hours', 'days')})
        manager['daily_coverage'] = {key: daily_counts([row[key] for row in daily], expected)
                                     for key in ('diamonds', 'days')}
        complete = (len(daily) == len(members) == expected and
                    (active_ids is None or aligned))
        available = lambda key: complete and all(row[key] is not None for row in daily)
        manager['daily'] = {
            'diamonds': sum(row['diamonds'] for row in daily) if available('diamonds') else None,
            'went_live': sum((row['hours'] or 0) > 0 or (row['diamonds'] or 0) > 0 or (row['days'] or 0) > 0 for row in daily) if complete else None,
            'valid_days': sum(row['days'] for row in daily) if available('days') else None,
            'active_rate': sum(row['days'] > 0 for row in daily) / max(1, manager['creator_count']) if available('days') else None,
        }
        if complete and not available('hours'):
            manager['daily']['went_live_partial'] = True
        if complete and any(not any(value is not None and value>0 for value in row.values()) and any(value is None for value in row.values()) for row in daily):
            if manager['daily']['went_live']==0:
                manager['daily']['went_live']=None
            manager['daily']['went_live_partial']=True
        manager['valid_days'] = manager['totals'].get('valid_days',sum(month_days) if members and len(month_days) == len(members) == expected
                                 and all(value is not None for value in month_days) else None)
        weeks=[calendar_window(history_for(member),7,end=cutoff,metric='hours') for member in members]
        manager['weekly_hours']=sum(row['diamonds'] for week in weeks for row in week) if len(members)==expected and all(row['diamonds'] is not None for week in weeks for row in week) else None
    data['managers'].sort(key=lambda manager: (manager['totals']['diamonds'] is None,
        -(manager['totals']['diamonds'] or 0), manager['name'].lower()))
    return data


class ManagerReports:
    def __init__(self,client):self.client=client;self.digest=None
    async def publish_due(self):
        db = self.client.database
        latest = db.latest_import()
        if not latest or latest.get('delivery_status') == 'manual':
            return 0
        with db.connect() as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            synced = conn.execute('SELECT delivered FROM website_report_outbox WHERE import_id=?',
                                  (latest['id'],)).fetchone() if 'website_report_outbox' in tables else None
            completed = conn.execute('SELECT import_id FROM manager_daily_delivery WHERE report_date=?',
                                     (latest['report_date'],)).fetchone()
        if not synced or not synced['delivered'] or (completed and completed['import_id'] == latest['id']):
            return 0
        pages = await self.publish(report_date=latest['report_date'], daily=True)
        if pages:
            with db.connect() as conn:
                conn.execute('INSERT OR REPLACE INTO manager_daily_delivery VALUES (?,?,?)',
                             (latest['report_date'], latest['id'], utcnow()))
        return pages

    async def publish(self, report_date=None, daily=False, manual=False):
        db=self.client.database
        channel=1554887728183640158 if daily else db.automation_channels().get('manager-performance')
        latest=db.latest_import()
        if not channel or (report_date is None and (not latest or latest.get('delivery_status')=='manual')):return 0
        report_date = report_date or latest['report_date']
        month = report_date[:7]
        data=await asyncio.to_thread(rpc,'discord_manager_performance',report_date=report_date)
        if daily and data['end'] != report_date:
            return 0
        settings = db.team_diamonds(month)
        if settings.get('target') is not None:
            data.setdefault('agency_targets', {})
            data['agency_targets'] = dict(data.get('agency_targets') or {}, diamonds=settings['target'])
        roster=await asyncio.to_thread(rpc,'import_member_roster')
        membership=await asyncio.to_thread(membership_at,db,report_date)
        source=await statistics_context(report_date)
        data=await asyncio.to_thread(enrich_summary,data,roster,db,membership,source)
        digest=hashlib.sha256(json.dumps([channel,data],sort_keys=True).encode()).hexdigest()
        if digest==self.digest and not daily:return 0
        logging.getLogger('aether.website_sync').info(
            'Manager summary %s: agency diamonds=%s; manager diamonds=%s; current creators=%s.',
            report_date, data['agency']['diamonds'],
            [(manager['name'], manager['totals']['diamonds']) for manager in data['managers']],
            sum(manager['creator_count'] for manager in data['managers']))
        counts = data['daily_coverage']['diamonds']
        has_target = bool((data.get('agency_targets') or {}).get('diamonds'))
        logging.getLogger('aether.website_sync').info(
            'Manager report %s daily diamonds verified=%s/%s, target configured=%s',
            report_date, counts['reported'], counts['expected'], has_target)
        prefix = f'manager-performance:{report_date}' if daily else 'manager-performance'
        if manual:
            prefix += f':manual-{uuid4().hex}'
        pages=build_reports(data)
        images=await asyncio.to_thread(render_manager_summary,data)
        for index,embed in enumerate(pages):
            embed.clear_fields()
            embed.description=f"Combined creator performance | {data['start']} to {data['end']} (UK calendar dates)"
            if any(manager['daily'].get('went_live_partial') for manager in data['managers']):
                embed.description += '\n+ beside a LIVE count means a verified minimum; some activity history is missing.'
            for metric,coverage in data['coverage'].items():
                if coverage['reported']<coverage['expected']:
                    embed.description+=f"\n{metric}: {coverage['reported']}/{coverage['expected']} creators verified; known subtotal {fmt(coverage['known_total'])}. Full total unavailable."
            if data['daily_agency'] is None:
                embed.description += f"\nDaily diamonds verified for {counts['reported']}/{counts['expected']} creators. Check roster, report and previous-day baseline."
            if not has_target:
                embed.description += f"\nNo positive target for {month}. Use /set-team-target for that month."
            embed.set_image(url='attachment://aether-manager-summary.png')
            await self.client.publisher.upsert(f'{prefix}:{index}',channel,embed=embed,
                edit_existing=not daily,
                files_factory=lambda index=index: [discord.File(BytesIO(images[index]),filename='aether-manager-summary.png')])
        with db.connect() as conn:
            old=[r[0] for r in conn.execute("SELECT message_key FROM discord_messages WHERE message_key LIKE ? AND status<>'deleted'", (prefix+':%',)) if r[0].count(':')==prefix.count(':')+1]
        for key in old:
            if int(key.rsplit(':',1)[1])>=len(pages):await self.client.publisher.delete(key)
        self.digest=digest
        return len(pages)
