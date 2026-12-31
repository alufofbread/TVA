# AETHER leagues and diamond tiers

Monthly imported diamonds determine these tiers and leagues. A boundary is inclusive.

| Tier | Minimum diamonds | League |
|---|---:|---|
| 1 | 0 | Rising |
| 2 | 100,000 | Star |
| 3 | 200,000 | Premier |
| 4 | 300,000 | Premier |
| 5 | 500,000 | Elite |
| 6 | 700,000 | Elite |
| 7 | 1,000,000 | Millionaire |
| 8 | 1,600,000 | Millionaire |
| 9 | 2,500,000 | Icon |
| 10 | 5,000,000 | Icon |

There is no tier 0. League changes occur at 100k, 200k, 500k, 1m and 2.5m.
Incentive tiers, referral reward tiers and L0?L5 activity levels are separate
systems and retain their existing rules. Website verified leagues require a
complete calendar-month report; partial-month progress is not a confirmed award.
Use the supplied Rising, Star, Premier, Elite, Millionaire and Icon PNG badges.
The Support Bot and FT Notifier have no independent league classifier.

## Calendar awards

The profile contract is Supabase creator_calendar_league(creator), installed by
aether-site migration 042. Both clients use the London calendar. Active
league_rules define league thresholds. The SQL diamond_tier function returns
the independent 1-10 tier. Rank 3 is Premier, covering diamond tiers 3 and 4.

A new creator gets Rising immediately. A completed prior month sets the award.
Carry forward the last verified award with its date during a reporting gap.
A missing metric remains unknown. Only the latest month-to-date total drives
the projection and progress toward the next league. A corrected final report
supersedes the earlier result for that month. Historical report views keep
their explicit reporting date. Local importer tiers are an achievement cache
and never determine profile artwork.
