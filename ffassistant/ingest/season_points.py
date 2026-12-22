"""Sync each league's season fantasy points (weeks 1-17, the league's own
scoring) into league_season_points, for the Draft vs. Finish tab.

Read-only against every platform. Each platform gets there differently:
- ESPN: its player list sorted by season points, with per-week league-scored
  points, so weeks and games played are both exact.
- Yahoo: its player list sorted by season points, league-scored but only as
  a season total, so later weeks are subtracted and games played come from
  Sleeper's weekly stats (Yahoo has no games-played stat).
- Sleeper: raw weekly stats for every player, scored with the league's own
  scoring_settings.

Expects `conn` to have `row_factory = sqlite3.Row`.
"""

import sqlite3

from ffassistant.connectors import espn as espn_api
from ffassistant.connectors import sleeper as sleeper_api
from ffassistant.connectors import yahoo as yahoo_api
from ffassistant.draft_finish import FINISH_THROUGH_WEEK, POOL_SIZES
from ffassistant.name_matching import match_player, normalize
from ffassistant.nfl_teams import canonical_team_code
from ffassistant.season import smart_current_week

# The NFL regular season's last week; weeks past FINISH_THROUGH_WEEK up to
# this one are left out of a finish.
LAST_REGULAR_SEASON_WEEK = 18


def weeks_played(current_week: int | None) -> int:
    """The last week with games so far: the current week (possibly in
    progress), or the whole regular season once smart_current_week has
    nothing (after the season)."""
    return LAST_REGULAR_SEASON_WEEK if current_week is None else current_week


def sync_season_points(
    conn: sqlite3.Connection,
    league_id: int,
    season: int,
    sleeper_stats_cache: dict | None = None,
) -> int:
    """Full-replace this league/season's league_season_points. Returns the
    number of rows stored. `sleeper_stats_cache` ({week: stats}) lets several
    leagues in one run share Sleeper's weekly stats instead of refetching."""
    league = conn.execute(
        "SELECT platform, platform_league_id FROM leagues WHERE league_id = ?", (league_id,)
    ).fetchone()
    if league is None:
        raise ValueError(f"League {league_id} not found")

    last_week = weeks_played(smart_current_week(conn, season))
    counted_weeks = list(range(1, min(FINISH_THROUGH_WEEK, last_week) + 1))
    cache = sleeper_stats_cache if sleeper_stats_cache is not None else {}
    platform = league["platform"]

    if platform == "espn":
        rows = espn_api.get_season_points(
            int(league["platform_league_id"]), season, POOL_SIZES, through_week=FINISH_THROUGH_WEEK
        )
    elif platform == "yahoo":
        rows = yahoo_api.get_season_points(
            league["platform_league_id"],
            POOL_SIZES,
            subtract_weeks=list(range(FINISH_THROUGH_WEEK + 1, last_week + 1)),
        )
        games = _sleeper_games_played(season, counted_weeks, cache)
        for row in rows:
            row["games_played"] = games.get(_games_key(row["full_name"], row["position"], row["nfl_team"]))
            if row["games_played"] is None and row["position"] != "DST":
                # Sleeper lists fullbacks as FB, not RB, so fall back to name + team.
                row["games_played"] = games.get((normalize(row["full_name"]), canonical_team_code(row["nfl_team"])))
    elif platform == "sleeper":
        scoring = sleeper_api.get_league_settings(league["platform_league_id"])["scoring"]
        rows = _sleeper_rows(season, counted_weeks, scoring, cache)
    else:
        raise ValueError(f"No season points source for platform {platform!r}")

    _store(conn, league_id, season, platform, rows)
    return len(rows)


def _games_key(name: str, position: str, nfl_team: str | None) -> tuple:
    # Defenses go by team, since platforms name them differently ("Detroit",
    # "Lions D/ST", "Detroit Lions").
    if position == "DST":
        return ("DST", canonical_team_code(nfl_team))
    return (normalize(name), position)


def _weekly_stats(season: int, weeks: list[int], cache: dict) -> dict[int, dict]:
    for week in weeks:
        if week not in cache:
            cache[week] = sleeper_api.get_weekly_stats(season, week)
    return {week: cache[week] for week in weeks}


def _sleeper_games_played(season: int, weeks: list[int], cache: dict) -> dict[tuple, int]:
    lookup = sleeper_api.get_players_lookup()
    games: dict[tuple, int] = {}
    for stats_by_player in _weekly_stats(season, weeks, cache).values():
        for sleeper_id, stats in stats_by_player.items():
            info = lookup.get(sleeper_id)
            if not info or not stats.get("gp"):
                continue
            position = sleeper_api._map_position(info.get("position"))
            name = sleeper_api.player_display_name(info)
            keys = {_games_key(name, position, info.get("team"))}
            if position != "DST":
                keys.add((normalize(name), canonical_team_code(info.get("team"))))
            for key in keys:
                games[key] = games.get(key, 0) + 1
    return games


def _sleeper_rows(season: int, weeks: list[int], scoring: dict, cache: dict) -> list[dict]:
    """Every player at a pool position, scored with the league's own rules,
    trimmed to the same pool size as the other platforms."""
    lookup = sleeper_api.get_players_lookup()
    totals: dict[str, dict] = {}
    for stats_by_player in _weekly_stats(season, weeks, cache).values():
        for sleeper_id, stats in stats_by_player.items():
            info = lookup.get(sleeper_id)
            position = sleeper_api._map_position(info.get("position")) if info else None
            if position not in POOL_SIZES:
                continue
            entry = totals.setdefault(
                sleeper_id,
                {
                    "full_name": sleeper_api.player_display_name(info),
                    "position": position,
                    "nfl_team": info.get("team"),
                    "points": 0.0,
                    "games_played": 0,
                },
            )
            entry["points"] += sleeper_api.score_stats(stats, scoring)
            if stats.get("gp"):
                entry["games_played"] += 1

    rows = []
    for position, size in POOL_SIZES.items():
        at_position = sorted(
            (r for r in totals.values() if r["position"] == position), key=lambda r: r["points"], reverse=True
        )
        rows.extend({**r, "points": round(r["points"], 2)} for r in at_position[:size])
    return rows


def _store(conn: sqlite3.Connection, league_id: int, season: int, source: str, rows: list[dict]) -> None:
    matched = [
        (
            row,
            match_player(conn, source, row["full_name"], row["position"], queue_unresolved=False),
        )
        for row in rows
    ]
    conn.execute("DELETE FROM league_season_points WHERE league_id = ? AND season = ?", (league_id, season))
    # Highest points first, so if two players share a name and position the
    # better one keeps the row.
    for row, player_id in sorted(matched, key=lambda m: m[0]["points"], reverse=True):
        conn.execute(
            "INSERT OR IGNORE INTO league_season_points "
            "(league_id, season, platform_name, position, nfl_team, player_id, points, games_played) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                league_id,
                season,
                row["full_name"],
                row["position"],
                canonical_team_code(row["nfl_team"]),
                player_id,
                row["points"],
                row["games_played"],
            ),
        )
    conn.commit()
