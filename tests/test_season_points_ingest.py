import sqlite3
import unittest
from unittest.mock import patch

from ffassistant.db import SCHEMA_PATH
from ffassistant.ingest import season_points


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute("INSERT INTO players (player_id, full_name, position, nfl_team) VALUES (1, 'Kyle Juszczyk', 'RB', 'SF')")
    conn.execute("INSERT INTO players (player_id, full_name, position, nfl_team) VALUES (2, 'Puka Nacua', 'WR', 'LAR')")
    return conn


def _league(conn, platform, platform_league_id):
    conn.execute(
        "INSERT INTO leagues (league_id, name, platform, platform_league_id, team_count, active) VALUES (7, 'L', ?, ?, 10, 1)",
        (platform, platform_league_id),
    )


def _stored(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM league_season_points ORDER BY points DESC")]


SLEEPER_PLAYERS = {
    "100": {"full_name": "Puka Nacua", "position": "WR", "team": "LAR"},
    "200": {"full_name": "Kyle Juszczyk", "position": "FB", "team": "SF"},
    "300": {"full_name": "Some Lineman", "position": "OL", "team": "SF"},
}


class TestWeeksPlayed(unittest.TestCase):
    def test_current_week_or_whole_season(self):
        self.assertEqual(season_points.weeks_played(15), 15)
        self.assertEqual(season_points.weeks_played(None), 18)


@patch("ffassistant.ingest.season_points.smart_current_week", return_value=16)
class TestSyncSeasonPoints(unittest.TestCase):
    def test_espn_rows_are_matched_and_stored(self, _week):
        conn = _conn()
        _league(conn, "espn", "123")
        rows = [
            {"full_name": "Puka Nacua", "position": "WR", "nfl_team": "LA", "points": 250.5, "games_played": 14},
            {"full_name": "Nobody Known", "position": "WR", "nfl_team": "SF", "points": 90.0, "games_played": 12},
        ]
        with patch.object(season_points.espn_api, "get_season_points", return_value=rows) as get:
            count = season_points.sync_season_points(conn, 7, 2026)
        self.assertEqual(count, 2)
        self.assertEqual(get.call_args.args[:2], (123, 2026))
        stored = _stored(conn)
        self.assertEqual((stored[0]["player_id"], stored[0]["nfl_team"]), (2, "LAR"))  # team code canonicalized
        self.assertIsNone(stored[1]["player_id"])
        # A pool player with no match isn't queued for manual review.
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM unresolved_aliases").fetchone()[0], 0)

    def test_resync_replaces_rows(self, _week):
        conn = _conn()
        _league(conn, "espn", "123")
        row = {"full_name": "Puka Nacua", "position": "WR", "nfl_team": "LAR", "points": 1.0, "games_played": 1}
        with patch.object(season_points.espn_api, "get_season_points", return_value=[row]):
            season_points.sync_season_points(conn, 7, 2026)
            season_points.sync_season_points(conn, 7, 2026)
        self.assertEqual(len(_stored(conn)), 1)

    def test_yahoo_games_played_come_from_sleeper(self, _week):
        conn = _conn()
        _league(conn, "yahoo", "470.l.1")
        rows = [
            {"full_name": "Puka Nacua", "position": "WR", "nfl_team": "LAR", "points": 200.0, "games_played": None},
            # Sleeper lists him as FB, so this one matches by name and team.
            {"full_name": "Kyle Juszczyk", "position": "RB", "nfl_team": "SF", "points": 40.0, "games_played": None},
        ]
        weekly = {"100": {"gp": 1}, "200": {"gp": 1}}
        with (
            patch.object(season_points.yahoo_api, "get_season_points", return_value=rows) as get,
            patch.object(season_points.sleeper_api, "get_weekly_stats", return_value=weekly),
            patch.object(season_points.sleeper_api, "get_players_lookup", return_value=SLEEPER_PLAYERS),
        ):
            season_points.sync_season_points(conn, 7, 2026)
        self.assertEqual(get.call_args.kwargs["subtract_weeks"], [])  # week 18 not reached yet
        games = {r["platform_name"]: r["games_played"] for r in _stored(conn)}
        self.assertEqual(games, {"Puka Nacua": 16, "Kyle Juszczyk": 16})

    def test_yahoo_subtracts_week_18_after_the_season(self, week):
        week.return_value = None
        conn = _conn()
        _league(conn, "yahoo", "470.l.1")
        with (
            patch.object(season_points.yahoo_api, "get_season_points", return_value=[]) as get,
            patch.object(season_points.sleeper_api, "get_weekly_stats", return_value={}),
            patch.object(season_points.sleeper_api, "get_players_lookup", return_value={}),
        ):
            season_points.sync_season_points(conn, 7, 2026)
        self.assertEqual(get.call_args.kwargs["subtract_weeks"], [18])

    def test_sleeper_scores_with_league_settings(self, _week):
        conn = _conn()
        _league(conn, "sleeper", "999")
        weekly = {"100": {"rec": 5, "rec_yd": 60, "gp": 1}, "300": {"gp": 1}}
        with (
            patch.object(season_points.sleeper_api, "get_league_settings", return_value={"scoring": {"rec": 0.5, "rec_yd": 0.1}}),
            patch.object(season_points.sleeper_api, "get_weekly_stats", return_value=weekly) as stats,
            patch.object(season_points.sleeper_api, "get_players_lookup", return_value=SLEEPER_PLAYERS),
        ):
            season_points.sync_season_points(conn, 7, 2026)
        self.assertEqual(stats.call_count, 16)  # weeks 1-16 so far
        stored = _stored(conn)
        self.assertEqual(len(stored), 1)  # the lineman isn't at a pool position
        self.assertEqual((stored[0]["points"], stored[0]["games_played"]), (16 * 8.5, 16))


if __name__ == "__main__":
    unittest.main()
