"""Draft vs. Finish: where each pick was drafted at his position against
where he actually finished. Pure and DB-free, same split as starters.py and
trade_finder.py; ffassistant.api.draft_finish feeds it.

"Drafted as RB3" is the order the league took that position in, by pick
number. "Finished RB8" is his rank by season points among everyone at the
position in that league's own scoring (league_season_points), drafted or
not, so a waiver-wire breakout pushes drafted players down just as it should.
"""

import math

# Weeks 1-17 count toward a finish (Keith's call, 2026-12-22): the full
# fantasy season including playoffs, leaving out week 18.
FINISH_THROUGH_WEEK = 17

# How many players per position each sync pulls from the platform. A drafted
# player outside this pool shows as "outside the top N" rather than a rank.
POOL_SIZES = {"QB": 60, "RB": 125, "WR": 175, "TE": 80, "DST": 32, "K": 40}


def _competition_ranks(rows: list[dict], key: str) -> dict[int, int]:
    """{index into rows: rank} by `key` descending, ties sharing a rank
    (1, 2, 2, 4)."""
    order = sorted(range(len(rows)), key=lambda i: rows[i][key], reverse=True)
    ranks = {}
    for place, i in enumerate(order, start=1):
        prev = order[place - 2] if place > 1 else None
        if prev is not None and rows[prev][key] == rows[i][key]:
            ranks[i] = ranks[prev]
        else:
            ranks[i] = place
    return ranks


def min_games_for_ppg(pool: list[dict]) -> int | None:
    """Fewest games a player needs for a per-game rank: half the most games
    anyone in the pool has played, rounded up, so it tracks however far into
    the season the data runs. None when the platform gave no game counts."""
    games = [p["games_played"] for p in pool if p.get("games_played") is not None]
    if not games or max(games) == 0:
        return None
    return math.ceil(max(games) / 2)


def compute_draft_finish(picks: list[dict], pool: list[dict]) -> dict:
    """picks: [{draft_pick_id, pick_number, player_id, position}]; pool:
    [{player_id (nullable), position, points, games_played (nullable)}].

    Returns {'min_games': int | None, 'picks': {draft_pick_id: {...}}} where
    each pick's entry has drafted_pos_rank, in_pool, finish_points,
    finish_rank, finish_delta, games_played, ppg, ppg_rank, ppg_delta.
    A positive delta means he finished better than he was drafted (drafted
    RB8, finished RB3 is +5); negative means worse.
    """
    min_games = min_games_for_ppg(pool)

    # Rank the pool within each position, by total and by per-game.
    by_position: dict[str, list[dict]] = {}
    for row in pool:
        by_position.setdefault(row["position"], []).append(row)

    finish_by_player: dict[tuple[int, str], dict] = {}
    for position, rows in by_position.items():
        total_ranks = _competition_ranks(rows, "points")
        ppg_rows = []
        for i, row in enumerate(rows):
            games = row.get("games_played")
            ppg = row["points"] / games if games else None
            ppg_rows.append({"i": i, "ppg": ppg})
        qualified = [
            r for r in ppg_rows if r["ppg"] is not None and min_games and rows[r["i"]]["games_played"] >= min_games
        ]
        ppg_ranks = {qualified[j]["i"]: rank for j, rank in _competition_ranks(qualified, "ppg").items()}

        for i, row in enumerate(rows):
            if row.get("player_id") is None:
                continue
            finish_by_player[(row["player_id"], position)] = {
                "finish_points": row["points"],
                "finish_rank": total_ranks[i],
                "games_played": row.get("games_played"),
                "ppg": round(ppg_rows[i]["ppg"], 2) if ppg_rows[i]["ppg"] is not None else None,
                "ppg_rank": ppg_ranks.get(i),
            }

    results = {}
    drafted_count: dict[str, int] = {}
    for pick in sorted(picks, key=lambda p: p["pick_number"]):
        position = pick.get("position")
        if pick.get("player_id") is None or not position:
            continue
        drafted_count[position] = drafted_count.get(position, 0) + 1
        drafted_rank = drafted_count[position]

        finish = finish_by_player.get((pick["player_id"], position))
        entry = {
            "drafted_pos_rank": drafted_rank,
            "in_pool": finish is not None,
            "finish_points": None,
            "finish_rank": None,
            "finish_delta": None,
            "games_played": None,
            "ppg": None,
            "ppg_rank": None,
            "ppg_delta": None,
        }
        if finish:
            entry.update(finish)
            entry["finish_delta"] = drafted_rank - finish["finish_rank"]
            if finish["ppg_rank"] is not None:
                entry["ppg_delta"] = drafted_rank - finish["ppg_rank"]
        results[pick["draft_pick_id"]] = entry

    return {"min_games": min_games, "picks": results}
