import unittest

from ffassistant.draft_finish import compute_draft_finish, min_games_for_ppg


def pick(pick_id, pick_number, player_id, position):
    return {"draft_pick_id": pick_id, "pick_number": pick_number, "player_id": player_id, "position": position}


def pooled(player_id, position, points, games=14):
    return {"player_id": player_id, "position": position, "points": points, "games_played": games}


class TestComputeDraftFinish(unittest.TestCase):
    def test_drafted_rank_follows_pick_order_within_position(self):
        picks = [pick(1, 1, 10, "RB"), pick(2, 2, 20, "WR"), pick(3, 3, 11, "RB")]
        result = compute_draft_finish(picks, [pooled(10, "RB", 100), pooled(11, "RB", 200), pooled(20, "WR", 50)])
        self.assertEqual(result["picks"][1]["drafted_pos_rank"], 1)
        self.assertEqual(result["picks"][3]["drafted_pos_rank"], 2)
        self.assertEqual(result["picks"][2]["drafted_pos_rank"], 1)

    def test_drafted_rb3_finishing_rb8_is_minus_5(self):
        picks = [pick(i, i, i, "RB") for i in range(1, 4)]
        # Players 101-107 are undrafted and outscore player 3 (drafted RB3).
        pool = [pooled(1, "RB", 300), pooled(2, "RB", 290)]
        pool += [pooled(100 + i, "RB", 250 - i) for i in range(1, 6)]
        pool += [pooled(3, "RB", 200)]
        result = compute_draft_finish(picks, pool)["picks"][3]
        self.assertEqual(result["finish_rank"], 8)
        self.assertEqual(result["finish_delta"], -5)

    def test_unmatched_pool_players_still_count_toward_ranks(self):
        result = compute_draft_finish([pick(1, 1, 5, "WR")], [pooled(None, "WR", 300), pooled(5, "WR", 200)])
        self.assertEqual(result["picks"][1]["finish_rank"], 2)

    def test_ties_share_a_rank(self):
        picks = [pick(1, 1, 1, "TE"), pick(2, 2, 2, "TE")]
        result = compute_draft_finish(picks, [pooled(1, "TE", 100), pooled(2, "TE", 100)])["picks"]
        self.assertEqual((result[1]["finish_rank"], result[2]["finish_rank"]), (1, 1))

    def test_player_outside_pool_has_no_finish(self):
        result = compute_draft_finish([pick(1, 1, 9, "QB")], [pooled(1, "QB", 300)])["picks"][1]
        self.assertFalse(result["in_pool"])
        self.assertIsNone(result["finish_rank"])
        self.assertIsNone(result["finish_delta"])

    def test_ppg_rank_skips_players_below_min_games(self):
        picks = [pick(1, 1, 1, "RB"), pick(2, 2, 2, "RB")]
        # Player 3 averages 30/g but only played 2 of 14 games.
        pool = [pooled(1, "RB", 200, 14), pooled(2, "RB", 150, 10), pooled(3, "RB", 60, 2)]
        result = compute_draft_finish(picks, pool)
        self.assertEqual(result["min_games"], 7)
        self.assertEqual(result["picks"][1]["ppg_rank"], 2)  # 14.3/g behind player 2's 15.0/g
        self.assertEqual(result["picks"][2]["ppg_rank"], 1)
        self.assertEqual(result["picks"][2]["ppg_delta"], 1)
        self.assertEqual(result["picks"][2]["ppg"], 15.0)

    def test_no_ppg_without_game_counts(self):
        result = compute_draft_finish([pick(1, 1, 1, "WR")], [pooled(1, "WR", 100, None)])
        self.assertIsNone(result["min_games"])
        self.assertIsNone(result["picks"][1]["ppg"])
        self.assertIsNone(result["picks"][1]["ppg_rank"])

    def test_empty_pick_is_skipped(self):
        result = compute_draft_finish([pick(1, 1, None, None)], [pooled(1, "WR", 100)])
        self.assertEqual(result["picks"], {})


class TestMinGamesForPpg(unittest.TestCase):
    def test_half_the_most_games_rounded_up(self):
        self.assertEqual(min_games_for_ppg([pooled(1, "QB", 0, 15), pooled(2, "QB", 0, 3)]), 8)

    def test_none_without_counts(self):
        self.assertIsNone(min_games_for_ppg([pooled(1, "QB", 0, None)]))


if __name__ == "__main__":
    unittest.main()
