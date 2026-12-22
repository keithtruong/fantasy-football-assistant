import unittest
from unittest.mock import MagicMock, patch

from ffassistant.connectors import yahoo


def _player(key, name, position, team, points):
    return {
        "player": [
            [{"player_key": key}, {"name": {"full": name}}, [], {"editorial_team_abbr": team}, {"display_position": position}],
            {"player_stats": {}},
            {"player_points": {"total": points}},
        ]
    }


def _response(*players):
    entries = {str(i): p for i, p in enumerate(players)}
    entries["count"] = len(players)
    return {"fantasy_content": {"league": [{}, {"players": entries}]}}


EMPTY_PAGE = {"fantasy_content": {"league": [{}, {"players": []}]}}


class TestParsePlayerPoints(unittest.TestCase):
    def test_parses_league_scored_points(self):
        parsed = yahoo._parse_player_points(_response(_player("470.p.1", "Detroit", "DEF", "Det", "120.5")))
        self.assertEqual(
            parsed,
            [{"player_key": "470.p.1", "full_name": "Detroit", "position": "DST", "nfl_team": "Det", "points": 120.5}],
        )

    def test_empty_page(self):
        self.assertEqual(yahoo._parse_player_points(EMPTY_PAGE), [])


class TestGetSeasonPoints(unittest.TestCase):
    @patch("ffassistant.connectors.yahoo._connect")
    def test_pages_and_subtracts_later_weeks(self, connect):
        league = MagicMock()
        connect.return_value = league
        season_page = _response(
            _player("470.p.1", "Puka Nacua", "WR", "LAR", "200.0"),
            _player("470.p.2", "Dual Guy", "WR,TE", "SF", "80.0"),
        )
        week_18 = _response(_player("470.p.1", "Puka Nacua", "WR", "LAR", "15.0"))
        league.yhandler.get.side_effect = [season_page, week_18]

        rows = yahoo.get_season_points("470.l.1", {"WR": 30}, subtract_weeks=[18])

        self.assertEqual([(r["full_name"], r["position"], r["points"]) for r in rows],
                         [("Puka Nacua", "WR", 185.0), ("Dual Guy", "WR", 80.0)])
        first_uri = league.yhandler.get.call_args_list[0].args[0]
        self.assertIn("position=WR;sort=PTS;sort_type=season;start=0;count=25", first_uri)
        self.assertIn("week=18", league.yhandler.get.call_args_list[1].args[0])


if __name__ == "__main__":
    unittest.main()
