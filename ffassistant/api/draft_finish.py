import datetime

from flask import Blueprint, abort, jsonify, request

from ffassistant.api import get_db
from ffassistant.draft_finish import FINISH_THROUGH_WEEK, POOL_SIZES, compute_draft_finish

draft_finish_bp = Blueprint("draft_finish", __name__, url_prefix="/api/leagues/<int:league_id>/draft_finish")


@draft_finish_bp.get("")
def get_draft_finish(league_id):
    """Every pick with where he was drafted at his position against where he
    finished (season points in this league's own scoring, weeks 1-17), plus
    Keith's boom/bust marks and end-of-season notes. Finish fields are null until the season points
    have been synced (synced_at is null then)."""
    db = get_db()
    season = request.args.get("season", type=int) or datetime.date.today().year

    picks = [
        dict(row)
        for row in db.execute(
            """
            SELECT dp.draft_pick_id, dp.round, dp.pick_number, dp.team_id, dp.outcome, dp.finish_notes,
                   COALESCE(t.display_name, t.team_name) AS team_name,
                   p.player_id, p.full_name, p.position
            FROM draft_picks dp
            JOIN teams t ON t.team_id = dp.team_id
            LEFT JOIN players p ON p.player_id = dp.player_id
            WHERE dp.league_id = ? AND dp.season = ?
            ORDER BY dp.pick_number
            """,
            (league_id, season),
        )
    ]
    pool = [
        dict(row)
        for row in db.execute(
            "SELECT player_id, position, points, games_played FROM league_season_points "
            "WHERE league_id = ? AND season = ?",
            (league_id, season),
        )
    ]
    synced_at = db.execute(
        "SELECT MAX(fetched_at) AS synced_at FROM league_season_points WHERE league_id = ? AND season = ?",
        (league_id, season),
    ).fetchone()["synced_at"]

    finish = compute_draft_finish(picks, pool) if pool else {"min_games": None, "picks": {}}
    for pick in picks:
        pick.update(finish["picks"].get(pick["draft_pick_id"], {}))

    return jsonify(
        {
            "synced_at": synced_at,
            "through_week": FINISH_THROUGH_WEEK,
            "min_games": finish["min_games"],
            "pool_sizes": POOL_SIZES,
            "picks": picks,
        }
    )


@draft_finish_bp.post("/sync")
def sync_draft_finish(league_id):
    """Pulls this league's season points from its platform (read-only) and
    replaces the stored ones. Takes a few seconds to a minute, depending on
    the platform."""
    from ffassistant.ingest.season_points import sync_season_points

    db = get_db()
    body = request.get_json(silent=True) or {}
    season = int(body.get("season") or datetime.date.today().year)
    if db.execute("SELECT 1 FROM leagues WHERE league_id = ?", (league_id,)).fetchone() is None:
        abort(404, description="League not found")
    try:
        count = sync_season_points(db, league_id, season)
    except Exception as e:  # a platform being down or an expired login
        abort(502, description=f"Couldn't sync season points: {e}")
    return jsonify({"rows": count})
