from __future__ import annotations

from datetime import date, timedelta
from report_window import snapshots, daily_value, uk_today
from dashboard.style import text_width, league_name
from config import TIER_THRESHOLDS
from pathlib import Path
from branding import BRAND_SHORT, LOGO_PATH

from functools import lru_cache
from PIL import Image, ImageDraw, ImageOps

from database import Creator, Referral, next_referral_reward, referral_reward_for_diamonds
from dashboard.style import (
    circular_avatar,
    downsample,
    draw_aether_logo,
    fit_text,
    format_hours,
    format_int,
    league_color,
    line,
)
from dashboard.creator_theme import COLORS, canvas, rounded, text, rail, bloom, diamond
from dashboard.trends import TrendPoint, load_creator_daily_trends
from dashboard.league_badges import BADGES, badge_name, draw_badge


ACTIVENESS_LEVELS = [
    (0, 0, 0, 0),
    (1, 8, 20, 100),
    (2, 11, 30, 100),
    (3, 15, 40, 100),
    (4, 18, 60, 100),
    (5, 22, 80, 100),
]


def _metric(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, label: str, value: str, accent: str) -> None:
    rounded(draw, (x, y, x + w, y + 112), 9, COLORS["panel"], COLORS["border"])
    primary = label == "Total Diamonds"
    size = 36 if primary else 30
    bloom(draw, (x+w-100,y+7,x+w-22,y+40), accent, 38 if primary else 20, 17)
    text(draw, (x + 22, y + 42), fit_text(value, w - 40, size, True), size, COLORS["text"], True, "lm")
    if primary:
        diamond(draw, x+w-25, y+78, 5, accent, outline=True)
    text(draw, (x + 22, y + 78), label.upper(), 12, COLORS["muted"], True, "lm")
    line(draw, (x + 22, y + 92, x + 54, y + 92), accent, 2)


# Reward Journey, published 1 December 2026. These display-only milestones
# are independent of the performance tiers and never trigger payments.
# Each row is diamonds, live hours, valid days.
MONTHLY_REWARDS = (
    (50_000, 30, 11), (100_000, 40, 15), (200_000, 60, 18),
    (300_000, 60, 18), (500_000, 80, 22), (700_000, 80, 22),
    (1_000_000, 80, 22), (1_600_000, 80, 22),
    (2_500_000, 100, 25), (5_000_000, 100, 25),
)


def _reward_tier(snapshot):
    values = tuple(snapshot.get(key) for key in ('diamonds', 'hours', 'days'))
    if None in values or not snapshot.get('end'):
        return None
    return sum(all(actual >= required for actual, required in zip(values, row))
               for row in MONTHLY_REWARDS)


@lru_cache(maxsize=10)
def _gift_image(tier):
    """Ten gift illustrations in chart order, five per row."""
    if not 1 <= tier <= len(MONTHLY_REWARDS):
        raise ValueError("Unknown reward tier")
    row, col = divmod(tier - 1, 5)
    with Image.open(Path(__file__).parent / "assets" / "reward-gifts.png") as sheet:
        w, h = sheet.width // 5, sheet.height // 2
        tile = sheet.crop((col*w, row*h, (col+1)*w, (row+1)*h))
    return ImageOps.contain(tile.convert("RGB"), (224, 196), Image.Resampling.LANCZOS)


def _current_reward(draw, snapshot):
    text(draw,(1120,352),"CURRENT REWARD",17,COLORS["text"],True)
    tier = _reward_tier(snapshot)
    if tier is None:
        text(draw,(1124,437),"Awaiting monthly report",17,COLORS["muted"],True)
        return
    label = f"TIER {tier}" if tier else "NONE YET"
    rounded(draw,(1118,383,1238,521),13,"#201B3C","#554889")
    if tier:
        try:
            gift = _gift_image(tier)
            mask = Image.new("L", gift.size)
            ImageDraw.Draw(mask).rounded_rectangle((0,0,gift.width-1,gift.height-1),18,fill=255)
            draw._image.paste(gift,(2356-gift.width//2,874-gift.height//2),mask)
        except OSError:
            text(draw,(1178,437),"Gift",17,COLORS["text"],True,"mm")
    else:
        text(draw,(1178,437),"No gift yet",14,COLORS["muted"],True,"mm")
    text(draw,(1178,503),label,14,COLORS["purple"],True,"mm")
    goal = f"NEXT TIER {tier+1}" if tier < len(MONTHLY_REWARDS) else "TOP TIER REACHED"
    text(draw,(1498,363),goal,12,COLORS["purple"],True,"rm")
    diamonds, hours, days = MONTHLY_REWARDS[min(tier, len(MONTHLY_REWARDS)-1)]
    for y, name, value, accent in (
        (386, "Diamonds", (snapshot["diamonds"], diamonds, format_int), "purple"),
        (435, "Valid days", (snapshot["days"], days, str), "purple"),
        (484, "Live hours", (snapshot["hours"], hours, format_hours), "blue"),
    ):
        current, target, formatter = value
        text(draw,(1256,y+8),name.upper(),11,COLORS["muted"],True,"lm")
        _number(draw,(1498,y+8),f"{formatter(current)} / {formatter(target)}",158,13,"rm")
        rail(draw,1256,y+25,242,7,min(100,current/target*100),accent=COLORS[accent])


def _activeness_level(creator: Creator) -> int:
    level = 0
    for current_level, days, hours, diamonds in ACTIVENESS_LEVELS:
        if creator.days >= days and creator.hours >= hours and creator.diamonds >= diamonds:
            level = current_level
    return level


def _activeness_panel(draw: ImageDraw.ImageDraw, creator: Creator) -> None:
    rounded(draw, (36, 552, 650, 680), 10, COLORS["panel"], COLORS["border"])
    current_level = _activeness_level(creator)
    next_targets = ACTIVENESS_LEVELS[min(current_level + 1, len(ACTIVENESS_LEVELS) - 1)]

    text(draw, (62, 576), "ACTIVENESS", 13, COLORS["muted"], True)
    bloom(draw, (62, 600, 170, 654), "#8B66ED", 62, 18)
    rounded(draw, (62, 600, 170, 654), 16, "#242044", "#6E5BA5")
    text(draw, (116, 627), f"L{current_level}", 34, COLORS["purple"], True, "mm")
    text(draw, (194, 606), "MAX ACTIVITY" if current_level == 5 else "CREATOR ACTIVITY", 17, COLORS["text"], True)
    for index in range(5):
        segment_x = 492 + index * 24
        rounded(draw, (segment_x, 612, segment_x+15, 617), 2,
                COLORS["purple"] if index < current_level else "#30364B")
    if current_level >= ACTIVENESS_LEVELS[-1][0]:
        text(draw, (194, 632), "Max level reached for the month.", 14, COLORS["subtext"])
    else:
        _, days, hours, diamonds = next_targets
        text(draw, (194, 632), f"Next: {days} valid days, {hours}h live, {format_int(diamonds)} diamonds", 14, COLORS["subtext"])


def _best_day(points: list[TrendPoint], metric: str) -> TrendPoint | None:
    if not points:
        return None
    return max(points, key=lambda point: (getattr(point, metric), point.diamonds, point.new_followers, point.hours))


def _best_day_panel(draw: ImageDraw.ImageDraw, points: list[TrendPoint]) -> None:
    rounded(draw, (680, 552, 1038, 680), 10, COLORS["panel"], COLORS["border"])
    text(draw, (706, 576), "BEST DAY THIS MONTH", 13, COLORS["muted"], True)

    best_diamonds = _best_day(points, "diamonds")
    best_followers = _best_day(points, "new_followers")
    if best_diamonds is None or best_followers is None:
        text(draw, (706, 620), "No daily history yet", 18, COLORS["text"], True, "lm")
        text(draw, (706, 644), "Import daily sheets to build this.", 13, COLORS["subtext"])
        return

    for x, point, value, label, accent in (
        (706, best_diamonds, format_int(best_diamonds.diamonds), "DIAMONDS", COLORS["purple"]),
        (866, best_followers, f"{best_followers.new_followers:+,}", "FOLLOWERS", "#D39CD6"),
    ):
        rounded(draw, (x, 601, x+146, 666), 12, "#1B1B36", "#403454")
        line(draw, (x+14, 602, x+54, 602), accent)
        text(draw, (x+12, 620), fit_text(value, 123, 25, True), 25, COLORS["text"], True, "lm")
        text(draw, (x+12, 647), label, 9, accent, True, "lm")
        text(draw, (x+134, 647), point.report_date.strftime("%d %b").lstrip("0").upper(), 9, COLORS["subtext"], True, "rm")



def _referral_card(draw: ImageDraw.ImageDraw, x: int, y: int, referral: Referral, featured: bool = False) -> None:
    card_w = 408
    rounded(draw, (x, y, x + card_w, y + 180), 10, COLORS["panel"], COLORS["border"])
    if featured:
        bloom(draw, (x+210,y+8,x+370,y+36), "#9270EA", 36, 16)
        line(draw, (x+23,y+1,x+150,y+1), "#8970B9")
    achieved_tier, _ = referral_reward_for_diamonds(referral.diamonds)
    rounded(draw, (x+306,y+15,x+390,y+38), 11, "#28213F", "#504366")
    text(draw, (x+348,y+26), f"TIER {achieved_tier}", 10, COLORS["purple"], True, "mm")
    text(draw, (x + 18, y + 17), fit_text(referral.creator_name, 272, 18, True), 18, COLORS["text"], True)
    _, reward = referral_reward_for_diamonds(referral.diamonds)
    reward_label = f"£{reward} REWARD" if reward else "NO REWARD YET"
    reward_color = COLORS["green"] if reward else COLORS["muted"]
    text(draw, (x + card_w - 18, y + 82), reward_label.upper(), 10, reward_color, True, "ra")
    text(draw, (x + 18, y + 49), f"{format_int(referral.diamonds)} diamonds", 16, COLORS["gold"], True)
    text(draw, (x + 210, y + 49), format_hours(referral.hours), 16, COLORS["blue"], True)
    text(draw, (x + 18, y + 80), f"{referral.days_remaining} days remaining", 12, COLORS["subtext"], True)
    progress = max(0.0, min(1.0, 1 - referral.days_remaining / 30))
    rail(draw, x + 18, y + 111, card_w - 36, 8, progress * 100)
    next_reward = next_referral_reward(referral.diamonds)
    if next_reward is None:
        reward_progress = "Top referral reward reached: £65"
    else:
        next_tier, threshold, payout = next_reward
        reward_progress = f"Next: Tier {next_tier} — £{payout} at {format_int(threshold)} diamonds"
    text(draw, (x + 18, y + 143), reward_progress, 11, COLORS["muted"])


def _active_referrals_panel(draw: ImageDraw.ImageDraw, referrals: list[Referral]) -> None:
    x, y, w = 1070, 22, 446
    rounded(draw, (x, y, x + w, 698), 12, COLORS["panel_alt"], COLORS["border"])
    text(draw, (x + 22, y + 24), "ACTIVE REFERRALS", 16, COLORS["text"], True)
    visible_count = 3
    extra_count = max(0, len(referrals) - visible_count)
    header_count = f"+{extra_count}" if extra_count else str(len(referrals))
    rounded(draw, (x+w-65, y+17, x+w-20, y+44), 13, "#252044", "#494064")
    text(draw, (x+w-42, y+30), header_count, 13, COLORS["purple"], True, "mm")
    if not referrals:
        text(draw, (x + 22, y + 74), "No active referrals", 20, COLORS["text"], True)
        text(draw, (x + 22, y + 104), "Use /add-referral to start tracking one.", 13, COLORS["subtext"])
        return
    def target_completion(referral):
        target = next_referral_reward(referral.diamonds)
        return referral.diamonds / target[1] if target else 1.0

    closest = max(referrals[:visible_count], key=target_completion)
    for index, referral in enumerate(referrals[:visible_count]):
        _referral_card(draw, x + 19, y + 58 + index * 198, referral, referral is closest)


def _profile_icon(draw, x, y, kind, color, size=18):
    if kind == "diamonds":
        vertices = [(x-size,y-3),(x-size//2,y-size//2),(x+size//2,y-size//2),(x+size,y-3),(x,y+size)]
        draw.line([(a*2,b*2) for a,b in vertices+[vertices[0]]], fill=color, width=3)
        line(draw, (x-size,y-3,x+size,y-3), color)
        line(draw, (x-size//2,y-size//2,x,y+size), color)
        line(draw, (x+size//2,y-size//2,x,y+size), color)
    elif kind == "hours":
        draw.ellipse(((x-size)*2,(y-size)*2,(x+size)*2,(y+size)*2), outline=color, width=3)
        line(draw, (x,y-size+5,x,y), color, 2)
        line(draw, (x,y,x+size//2,y+4), color, 2)
    elif kind == "days":
        rounded(draw, (x-size,y-size,x+size,y+size), 4, "#101629", color)
        line(draw, (x-size,y-6,x+size,y-6), color)
        for dx in (-7, 2):
            for dy in (0,8):
                rounded(draw, (x+dx,y+dy,x+dx+3,y+dy+3), 1, color)
    else:
        draw.ellipse(((x-6)*2,(y-17)*2,(x+6)*2,(y-5)*2), outline=color, width=3)
        draw.arc(((x-15)*2,(y-2)*2,(x+15)*2,(y+22)*2),180,360,fill=color,width=3)
        line(draw, (x-15,y+10,x+15,y+10), color)


def _reported_days(points, days, history, end):
    if days not in (3, 7):
        raise ValueError("Expected 3 or 7 days")
    if history is None:
        values = {p.report_date: p.diamonds for p in points}
    else:
        totals = snapshots(history, 'diamonds')
        values = {day: daily_value(totals, day) for day in totals}
    return [dict(date=day, diamonds=values[day]) for day in sorted(values)
            if day <= end and values[day] is not None][-days:]


def _daily_diamonds_chart(draw, points, days, history, end):
    from dashboard.daily_graph import draw_daily_graph
    rows = _reported_days(points, days, history, end)
    text(draw,(44,508),"DAILY DIAMONDS",13,COLORS["subtext"],True)
    text(draw,(634,510),f"{len(rows)} OF {days} REPORTED DAYS / UK",10,COLORS["muted"],True,"ra")
    if rows:
        draw_daily_graph(draw,rows,(94,547,610,644),small=True)
    else:
        text(draw,(340,596),"Awaiting daily reports",17,COLORS["muted"],True,"mm")


def _number(draw, xy, value, width, size, anchor="mm"):
    while size > 9 and text_width(value, size, True) > width:
        size -= 1
    text(draw, xy, value, size, COLORS["text"], True, anchor)


def _league_goals(current, amount):
    # Multiple performance tiers can share a badge. Use the first floor only.
    floors = {}
    for tier, threshold in sorted(TIER_THRESHOLDS.items()):
        floors.setdefault(league_name(tier), threshold)
    if current not in floors:
        return None, None
    floor = floors[current]
    target = next(((name, value) for name, value in floors.items()
                   if value > floor and (amount is None or value > amount)), None)
    return (current, floor), target


def _goal(image, draw, x, heading, goal, amount, color, known):
    rounded(draw,(x,81,x+386,249),14,"#121A31","#364363")
    text(draw,(x+18,98),heading,14,color,True)
    if goal is None:
        title = "Highest league" if known else "Awaiting verification"
        text(draw,(x+18,136),title,20,COLORS["text"],True)
        return
    name, target = goal
    draw_badge(image, badge_name(name), (x+226,88,x+372,187))
    text(draw,(x+18,144),f"{target:,}",25,COLORS["text"],True,"lm")
    text(draw,(x+18,166),"DIAMONDS",11,COLORS["muted"],True)
    percent = 0 if amount is None else min(100, 100*amount/target) if target else 100
    rail(draw,x+18,192,350,9,percent,accent=color)
    detail = ("Awaiting report" if amount is None else "Maintained" if amount >= target
              else f"{target-amount:,} diamonds remaining")
    text(draw,(x+18,224),detail,14,COLORS["subtext"],True,"lm")


def render_creator_stats(creator: Creator, total_creators: int, output_path: Path, referrals: list[Referral] | None = None, trend_points: list[TrendPoint] | None = None, *, league_context=None, graph_history=None, graph_days=7, as_of=None, local_report=None) -> Path:
    # Referrals are intentionally hidden on this profile. Keep the argument and
    # referral renderers above so tracking, rewards, and existing callers survive.
    image, draw = canvas(1540, 720)
    snapshot = league_context or {}
    current_name = snapshot.get('name')
    display_tier = snapshot.get('tier')
    amount = snapshot.get('diamonds')
    performance = snapshot.get('performance_tier')
    points = load_creator_daily_trends(creator) if trend_points is None else trend_points
    start, end = snapshot.get('start'), snapshot.get('end')
    # Do not let a queued local import leak into the website reporting period.
    points = [p for p in points if start and end and start <= p.report_date.isoformat() <= end]
    if graph_history is not None:
        graph_history = [row for row in graph_history if end and str(row['report_date']) <= end]
    today = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of or uk_today()
    cutoff = min(today, date.fromisoformat(end)) if end else today
    panel = lambda box: rounded(draw, box, 18, COLORS["panel_alt"], COLORS["border"])

    # Identity / current league, following the supplied two-column reference.
    panel((20,20,662,181))
    bloom(draw,(40,48,145,153),COLORS["blue"],85,17)
    circular_avatar(image,draw,42,47,106,creator.creator_name,creator.rank,creator.avatar_path,league_color(display_tier) if display_tier else None, str(display_tier) if display_tier else None)
    if LOGO_PATH.exists():
        draw_aether_logo(image,draw,171,30,128,25,framed=False)
    else:
        text(draw,(174,33),"A E T H E R",13,COLORS["purple"],True)
    text(draw,(172,81),fit_text(creator.creator_name,300,36,True),36,COLORS["text"],True,"lm")
    text(draw,(174,112),"CREATOR NETWORK",10,COLORS["muted"],True)
    text(draw,(174,143),f"Rank #{creator.rank} of {total_creators}",16,COLORS["subtext"],True,"lm")
    rounded(draw,(486,39,642,161),14,"#15162E","#514675")
    text(draw,(564,55),"CURRENT LEAGUE",10,COLORS["muted"],True,"ma")
    if current_name and badge_name(current_name) in BADGES:
        draw_badge(image,badge_name(current_name),(500,69,628,143))
    else:
        text(draw,(564,106),'AWAITING DATA',12,COLORS['muted'],True,'mm')
    text(draw,(564,151),fit_text(current_name or "NOT CONFIRMED",145,10,True),10,COLORS["subtext"],True,"mm")

    # Month-to-date: one large diamond total, with secondary metrics beside it.
    panel((20,197,662,700))
    text(draw,(44,219),"MONTH TO DATE",20,COLORS["text"],True)
    text(draw,(634,231),f"{start or 'Pending'} - {end or 'awaiting sync'}",12,COLORS["muted"],True,"rm")
    text(draw,(47,288),"TOTAL DIAMONDS",11,COLORS["muted"],True)
    _number(draw,(44,344),format_int(amount) if amount is not None else "Pending",245,43,"lm")
    text(draw,(47,390),f"PERFORMANCE TIER {performance}" if performance else "AWAITING REPORT",10,COLORS["purple"],True,"lm")
    for x,value,label,kind,color in (
        (358,format_hours(snapshot['hours']) if snapshot.get('hours') is not None else '--',"LIVE HOURS","hours",COLORS["blue"]),
        (470,str(snapshot['days']) if snapshot.get('days') is not None else '--',"VALID DAYS","days",COLORS["purple"]),
        (584,format_int(snapshot['new_followers']) if snapshot.get('new_followers') is not None else '--',"FOLLOWERS","followers","#D397D6"),
    ):
        line(draw,(x-57,278,x-57,410),"#2B3049")
        _profile_icon(draw,x,299,kind,color,15)
        _number(draw,(x,356),value,102,19)
        text(draw,(x,391),label,10,COLORS["muted"],True,"mm")
    rounded(draw,(34,421,648,494),12,"#192341","#384C78")
    line(draw,(176,432,176,483),"#485981",2)
    if points:
        latest=max(points,key=lambda point:point.report_date)
        title = "YESTERDAY" if latest.report_date == today - timedelta(days=1) else "LATEST DAY"
        text(draw,(50,440),title,13,COLORS["blue"],True)
        text(draw,(50,474),latest.report_date.strftime("%d %b").upper(),11,COLORS["muted"],False,"lm")
        for x,value,label in ((251,format_int(latest.diamonds),"DIAMONDS"),(400,format_hours(latest.hours),"LIVE HOURS"),(552,f"{latest.new_followers:+,}","FOLLOWERS")):
            _number(draw,(x,447),value,138,19)
            text(draw,(x,477),label,9,COLORS["muted"],True,"mm")
    else:
        text(draw,(44,458),"Daily performance appears when reports are available.",14,COLORS["muted"])
    _daily_diamonds_chart(draw,points,graph_days,graph_history,cutoff)

    # Current award and current-month projection use published website rules.
    panel((682,20,1520,316))
    text(draw,(708,43),"LEAGUE JOURNEY",22,COLORS["text"],True)
    period = f"{snapshot.get('start') or 'Pending'}  -  {snapshot.get('end') or 'awaiting report'}"
    text(draw,(1494,55),period,13,COLORS["muted"],True,"rm")
    maintain, upgrade = _league_goals(current_name, amount)
    _goal(image,draw,706,"MAINTAIN",maintain,amount,COLORS["green"],bool(maintain))
    _goal(image,draw,1110,"RANK UP",upgrade,amount,COLORS["purple"],bool(maintain))
    projected = snapshot.get('projected') if amount is not None else None
    if projected and badge_name(projected) in BADGES:
        draw_badge(image,badge_name(projected),(706,256,787,309))
    text(draw,(798,274),"PROJECTED NEXT MONTH",11,COLORS['muted'],True,'lm')
    projection = projected or "Awaiting report"
    if projected and performance:
        projection += f"  ·  Tier {performance}"
    text(draw,(798,293),projection,16,COLORS['purple'],True,'lm')
    status = {'archived':'League at import', 'confirmed':'Current league confirmed', 'starting':'Starting league',
              'carried':'Previous close pending'}.get(snapshot.get('state'),'Awaiting verification')
    text(draw,(1494,273),status,12,COLORS['muted'],True,'rm')
    text(draw,(1494,294),snapshot.get('source_end') or '',13,COLORS['subtext'],True,'rm')

    # Activity and monthly rewards are independent.
    panel((682,334,1084,537))
    text(draw,(706,354),"ACTIVENESS",17,COLORS["text"],True)

    level=_activeness_level(creator)
    bloom(draw,(708,397,821,510),COLORS["blue"],50,15)
    draw.ellipse((710*2,393*2,830*2,513*2),outline="#303352",width=10)
    for i in range(level):
        draw.arc((710*2,393*2,830*2,513*2),-90+i*72,-90+i*72+64,
                 fill=COLORS["blue"] if i<3 else COLORS["purple"],width=10)
    text(draw,(770,431),"LEVEL",10,COLORS["muted"],True,"mm")
    text(draw,(770,469),str(level),44,COLORS["text"],True,"mm")
    text(draw,(853,409),"MAX ACTIVITY" if level==5 else f"NEXT LEVEL {level+1}",13,COLORS["purple"],True)
    _,days,hours,diamonds=ACTIVENESS_LEVELS[min(level+1,5)]
    text(draw,(853,445),f"{creator.days} / {days} valid days",13,COLORS["subtext"])
    rail(draw,853,469,204,6,min(100,creator.days/days*100),accent=COLORS["purple"])
    text(draw,(853,486),f"{format_hours(creator.hours)} / {hours}h",13,COLORS["subtext"])
    rail(draw,853,513,204,6,min(100,creator.hours/hours*100),accent=COLORS["blue"])

    panel((1100,334,1520,537))
    _current_reward(draw, snapshot)

    panel((682,555,1520,700))
    text(draw,(706,573),"PERSONAL BESTS",17,COLORS["text"],True)
    text(draw,(1494,583),f"THROUGH {end}" if end else "AWAITING SYNC",10,COLORS["muted"],True,"rm")
    if points:
        for x,metric,label,kind,color,formatter in (
            (732,"diamonds","BEST DIAMOND DAY","diamonds",COLORS["purple"],format_int),
            (1002,"hours","MOST LIVE HOURS","hours",COLORS["blue"],format_hours),
            (1270,"new_followers","MOST FOLLOWERS","followers","#D397D6",lambda v:f"{v:+,}"),
        ):
            point=_best_day(points,metric)
            _profile_icon(draw,x,639,kind,color,16)
            text(draw,(x+33,615),label,9,COLORS["muted"],True)
            text(draw,(x+33,646),fit_text(formatter(getattr(point,metric)),200,27,True),27,COLORS["text"],True,"lm")
            text(draw,(x+33,681),point.report_date.strftime("%d %b").upper(),11,color,True,"lm")
    else:
        text(draw,(708,637),"Your best days will appear after daily reports are imported.",18,COLORS["subtext"])
    final=downsample(image)
    output_path.parent.mkdir(parents=True,exist_ok=True)
    final.save(output_path,"PNG")
    return output_path
