"""Read-only Sleeper connector. Sleeper's API is public — no auth/credentials needed."""

import json
from pathlib import Path

import requests

from ffassistant.config import REPO_ROOT

BASE_URL = "https://api.sleeper.app/v1"
PLAYERS_CACHE_PATH = REPO_ROOT / "data" / "sleeper_players.json"

# Sleeper's own codes for bench/defense differ from this project's schema vocabulary.
POSITION_MAP = {"DEF": "DST"}
SLOT_NAME_MAP = {"BN": "BENCH", "DEF": "DST"}


def _map_position(sleeper_position: str | None) -> str | None:
    return POSITION_MAP.get(sleeper_position, sleeper_position)


def get_nfl_state() -> dict:
    """Sleeper's public NFL state endpoint — the real current NFL week, season,
    and season_type ('pre'/'regular'/'post'). Not tied to any specific league
    or account — usable as a general "what week is it" source regardless of
    which platforms a league is actually on (see ffassistant.season).
    """
    resp = requests.get(f"{BASE_URL}/state/nfl", timeout=10)
    resp.raise_for_status()
    return resp.json()


def get_players_lookup(cache_path: Path = PLAYERS_CACHE_PATH, force_refresh: bool = False) -> dict:
    """Sleeper's full player table (~5MB, changes rarely) — cached locally after first fetch."""
    if cache_path.exists() and not force_refresh:
        return json.loads(cache_path.read_text())

    resp = requests.get(f"{BASE_URL}/players/nfl", timeout=30)
    resp.raise_for_status()
    players = resp.json()

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(players))
    return players


def get_league_settings(sleeper_league_id: str) -> dict:
    """Returns {'team_count', 'scoring': {stat_key: points}, 'roster_slots': {slot_name: count}}."""
    resp = requests.get(f"{BASE_URL}/league/{sleeper_league_id}", timeout=30)
    resp.raise_for_status()
    data = resp.json()

    roster_slots: dict[str, int] = {}
    for slot in data.get("roster_positions", []):
        slot_name = SLOT_NAME_MAP.get(slot, slot)
        roster_slots[slot_name] = roster_slots.get(slot_name, 0) + 1

    return {
        "team_count": data.get("total_rosters"),
        "scoring": data.get("scoring_settings", {}),
        "roster_slots": roster_slots,
    }


def _fpts(settings: dict, prefix: str) -> float | None:
    """Sleeper splits points into a whole-number field and a separate 0-99
    decimal-cents field (e.g. fpts=135, fpts_decimal=30 -> 135.30) rather than
    one float — combines them, or None if the whole-number field is absent
    (observed missing on `fpts_against` for at least one league before any
    games had a result yet; treated the same as "not synced" elsewhere in
    this project rather than assumed to mean 0)."""
    whole = settings.get(prefix)
    if whole is None:
        return None
    return whole + settings.get(f"{prefix}_decimal", 0) / 100


def get_teams(sleeper_league_id: str) -> list[dict]:
    """One entry per team: platform_team_id, team_name, waiver_priority,
    wins/losses/ties, points_for/points_against, its raw player-id list, and
    the raw starters/reserve id lists (see get_roster_players — Sleeper has
    no per-player slot field like ESPN/Yahoo; it's these two id lists
    instead, which get_roster_players cross-references to attach each
    player's roster_status)."""
    users_resp = requests.get(f"{BASE_URL}/league/{sleeper_league_id}/users", timeout=30)
    users_resp.raise_for_status()
    users = {u["user_id"]: u for u in users_resp.json()}

    rosters_resp = requests.get(f"{BASE_URL}/league/{sleeper_league_id}/rosters", timeout=30)
    rosters_resp.raise_for_status()

    teams = []
    for roster in rosters_resp.json():
        owner = users.get(roster.get("owner_id"), {})
        team_name = (owner.get("metadata") or {}).get("team_name") or owner.get("display_name", "Unknown")
        settings = roster.get("settings") or {}
        teams.append(
            {
                "platform_team_id": str(roster["roster_id"]),
                "team_name": team_name,
                "waiver_priority": settings.get("waiver_position"),
                "wins": settings.get("wins"),
                "losses": settings.get("losses"),
                "ties": settings.get("ties"),
                "points_for": _fpts(settings, "fpts"),
                "points_against": _fpts(settings, "fpts_against"),
                "player_ids": roster.get("players") or [],
                "starters": roster.get("starters") or [],
                "reserve": roster.get("reserve") or [],
            }
        )
    return teams


def get_matchups(sleeper_league_id: str, week: int) -> list[dict]:
    """This week's opponent pairings, one entry per side: {platform_team_id,
    opponent_platform_team_id, points_for, points_against}.

    Sleeper groups rosters into a pairing via a shared matchup_id — a roster on a bye
    week has a matchup_id shared with no one else and is simply skipped.

    points_for/points_against come straight from each roster's own `points`
    field in this same weekly response — Sleeper reports that natively as a
    single week's score already (unlike get_teams()'s fpts, which is
    season-to-date cumulative), so no delta math is needed here.
    """
    resp = requests.get(f"{BASE_URL}/league/{sleeper_league_id}/matchups/{week}", timeout=30)
    resp.raise_for_status()
    rows = resp.json()

    rosters_by_matchup: dict[int, list[str]] = {}
    points_by_roster: dict[str, float | None] = {}
    for row in rows:
        roster_id = str(row["roster_id"])
        rosters_by_matchup.setdefault(row["matchup_id"], []).append(roster_id)
        points_by_roster[roster_id] = row.get("points")

    pairs = []
    for roster_ids in rosters_by_matchup.values():
        if len(roster_ids) != 2:
            continue  # bye week (lone roster) or unexpected grouping — skip rather than guess
        a, b = roster_ids
        pa, pb = points_by_roster.get(a), points_by_roster.get(b)
        pairs.append({"platform_team_id": a, "opponent_platform_team_id": b, "points_for": pa, "points_against": pb})
        pairs.append({"platform_team_id": b, "opponent_platform_team_id": a, "points_for": pb, "points_against": pa})
    return pairs


def get_roster_players(
    player_ids: list[str], players_lookup: dict, starters: list[str] | None = None, reserve: list[str] | None = None
) -> list[dict]:
    """Resolve Sleeper player IDs to structured info (name/position/team) via
    the cached lookup. `starters`/`reserve` (from get_teams) are cross-
    referenced per player_id to set roster_status: reserve wins over starters
    (a team can't simultaneously start and IR the same player, but check IR
    first regardless) — 'ir', else 'starter' if in the starters list, else
    'bench'. Feeds the Exposure page's Weekly Starters section."""
    starters = set(starters or [])
    reserve = set(reserve or [])

    resolved = []
    for pid in player_ids:
        info = players_lookup.get(pid)
        if not info:
            continue
        full_name = player_display_name(info)
        if pid in reserve:
            roster_status = "ir"
        elif pid in starters:
            roster_status = "starter"
        else:
            roster_status = "bench"
        resolved.append(
            {
                "source_player_id": pid,
                "full_name": full_name,
                "position": _map_position(info.get("position")),
                "nfl_team": info.get("team"),
                "injury_status": info.get("injury_status"),
                "roster_status": roster_status,
            }
        )
    return resolved


# Sleeper's projections carry pre-computed fantasy points for the three
# standard reception scorings — keyed by this project's reception-scoring
# vocabulary (see ffassistant.api.leagues.derive_reception_scoring).
PROJECTION_POINTS_KEY = {"full_ppr": "pts_ppr", "half_ppr": "pts_half_ppr", "non_ppr": "pts_std"}


def get_projection_rows(season: int, week: int) -> list[dict]:
    """Sleeper's raw weekly projection rows: each has player_id, a `player`
    block (first_name/last_name/position/team) and `stats` with
    pts_ppr/pts_half_ppr/pts_std already computed.

    Sleeper's documented API has no projections; this is the undocumented
    endpoint its own app uses (confirmed live 2026-10-10: ~3,300 rows). Those
    are standard scoring only — a league with custom rules (6-pt passing TDs,
    etc.) will be a little off, acceptable for a live-projection estimate.
    Being undocumented, it could change without notice; callers should treat
    a failure here as "no projections", not a fatal error.
    """
    resp = requests.get(
        f"https://api.sleeper.app/projections/nfl/{season}/{week}",
        params={"season_type": "regular", "position[]": ["QB", "RB", "WR", "TE", "K", "DEF"]},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def get_weekly_projections(season: int, week: int, reception_scoring: str) -> dict[str, float]:
    """{sleeper_player_id: projected fantasy points} for one week (see get_projection_rows)."""
    key = PROJECTION_POINTS_KEY[reception_scoring]
    return {
        str(row["player_id"]): row["stats"][key]
        for row in get_projection_rows(season, week)
        if row.get("stats", {}).get(key) is not None
    }


def get_live_matchup(
    sleeper_league_id: str, season: int, week: int, my_platform_team_id: str, reception_scoring: str
) -> dict | None:
    """Keith's matchup this week, live, for the Scoreboard tab — same shape as
    ffassistant.connectors.espn.get_live_matchup. Sleeper sends no team
    projections, so `projected`/`live_projected` are None and the Scoreboard
    computes both from get_weekly_projections (see
    ffassistant.scoreboard.build_side). An empty starter slot is "0" in
    Sleeper's starters list and is skipped.
    """
    resp = requests.get(f"{BASE_URL}/league/{sleeper_league_id}/matchups/{week}", timeout=30)
    resp.raise_for_status()
    rows = resp.json()

    mine = next((r for r in rows if str(r["roster_id"]) == str(my_platform_team_id)), None)
    if mine is None:
        return None
    other = None
    if mine.get("matchup_id") is not None:
        other = next(
            (r for r in rows if r.get("matchup_id") == mine["matchup_id"] and r["roster_id"] != mine["roster_id"]),
            None,
        )

    players_lookup = get_players_lookup()
    try:
        projections = get_weekly_projections(season, week, reception_scoring)
    except (requests.RequestException, KeyError, ValueError):
        projections = {}

    def side(row):
        starters = []
        for pid, points in zip(row.get("starters") or [], row.get("starters_points") or []):
            if pid == "0":
                continue
            info = players_lookup.get(pid, {})
            full_name = info.get("full_name") or f"{info.get('first_name', '')} {info.get('last_name', '')}".strip()
            starters.append(
                {
                    "full_name": full_name or pid,
                    "position": _map_position(info.get("position")),
                    # A DEF's player id is its team code; its lookup entry has no team.
                    "nfl_team": info.get("team") or (pid if info.get("position") == "DEF" else None),
                    "points": points,
                    "projected": projections.get(pid),
                }
            )
        return {
            "platform_team_id": str(row["roster_id"]),
            "score": row.get("points"),
            "projected": None,
            "live_projected": None,
            "starters": starters,
        }

    return {"me": side(mine), "opponent": side(other) if other else None}


def get_weekly_stats(season: int, week: int) -> dict[str, dict]:
    """{sleeper_player_id: raw stats} for every NFL player with stats that
    regular-season week (~2,200 rows). Undocumented, like the projections
    endpoint above, but the stat keys match a Sleeper league's own
    scoring_settings keys, so score_stats() gives that league's exact points.
    Each row also carries `gp` (1 when he played), which is this project's
    games-played source for platforms that have none (Yahoo)."""
    resp = requests.get(f"{BASE_URL}/stats/nfl/regular/{season}/{week}", timeout=30)
    resp.raise_for_status()
    return resp.json()


def score_stats(stats: dict, scoring: dict) -> float:
    """Fantasy points for one week's raw stats under a league's
    scoring_settings ({stat_key: points per unit})."""
    return sum(value * scoring[key] for key, value in stats.items() if key in scoring)


def player_display_name(info: dict) -> str:
    """The name this project already stores for a Sleeper player, defenses
    included ("Detroit Lions"), same as get_roster_players."""
    return info.get("full_name") or f"{info.get('first_name', '')} {info.get('last_name', '')}".strip()
