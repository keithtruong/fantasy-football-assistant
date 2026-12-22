from unittest.mock import patch

from tests.test_api import ApiTestCase

SEASON = 2026


class DraftFinishTestCase(ApiTestCase):
    """Reuses ApiTestCase's seeded league (4 teams) and players: Josh Allen
    (1, QB), Saquon Barkley (2, RB), Bijan Robinson (3, RB)."""

    def _draft(self):
        for player_id in (2, 3, 1):
            self.client.post("/api/leagues/1/draft_picks", json={"player_id": player_id, "season": SEASON})
        return {p["player_id"]: p for p in self._get()["picks"]}

    def _get(self):
        return self.client.get(f"/api/leagues/1/draft_finish?season={SEASON}").get_json()

    def _seed_points(self, rows):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.executemany(
            "INSERT INTO league_season_points (league_id, season, platform_name, position, player_id, points, games_played) "
            "VALUES (1, ?, ?, ?, ?, ?, ?)",
            [(SEASON, *row) for row in rows],
        )
        conn.commit()
        conn.close()


class TestGetDraftFinish(DraftFinishTestCase):
    def test_before_sync_picks_have_no_finish(self):
        self._draft()
        data = self._get()
        self.assertIsNone(data["synced_at"])
        self.assertEqual(len(data["picks"]), 3)
        self.assertTrue(all("finish_rank" not in p for p in data["picks"]))

    def test_finish_and_delta_after_sync(self):
        self._draft()
        self._seed_points(
            [
                ("Bijan Robinson", "RB", 3, 300.0, 14),
                ("Undrafted Guy", "RB", None, 250.0, 14),
                ("Saquon Barkley", "RB", 2, 200.0, 14),
                ("Josh Allen", "QB", 1, 350.0, 14),
            ]
        )
        picks = {p["player_id"]: p for p in self._get()["picks"]}
        barkley = picks[2]
        self.assertEqual(barkley["drafted_pos_rank"], 1)
        self.assertEqual(barkley["finish_rank"], 3)
        self.assertEqual(barkley["finish_delta"], -2)
        self.assertEqual(picks[3]["finish_delta"], 1)  # drafted RB2, finished RB1


class TestPickOutcome(DraftFinishTestCase):
    def _put(self, pick_id, outcome):
        return self.client.put(f"/api/leagues/1/draft_picks/{pick_id}/outcome", json={"outcome": outcome})

    def test_set_and_clear(self):
        pick_id = self._draft()[2]["draft_pick_id"]
        self.assertEqual(self._put(pick_id, "boom").status_code, 200)
        self.assertEqual({p["draft_pick_id"]: p for p in self._get()["picks"]}[pick_id]["outcome"], "boom")
        self._put(pick_id, None)
        self.assertIsNone({p["draft_pick_id"]: p for p in self._get()["picks"]}[pick_id]["outcome"])

    def test_rejects_unknown_outcome(self):
        pick_id = self._draft()[2]["draft_pick_id"]
        self.assertEqual(self._put(pick_id, "meh").status_code, 400)

    def test_unknown_pick_is_404(self):
        self.assertEqual(self._put(999, "bust").status_code, 404)


class TestPickFinishNotes(DraftFinishTestCase):
    def _put(self, pick_id, text):
        return self.client.put(f"/api/leagues/1/draft_picks/{pick_id}/finish_notes", json={"finish_notes": text})

    def _picks(self):
        return {p["draft_pick_id"]: p for p in self._get()["picks"]}

    def test_set_and_clear(self):
        pick_id = self._draft()[2]["draft_pick_id"]
        self.assertEqual(self._put(pick_id, "Carried me to the title").status_code, 200)
        self.assertEqual(self._picks()[pick_id]["finish_notes"], "Carried me to the title")
        self._put(pick_id, "")
        self.assertIsNone(self._picks()[pick_id]["finish_notes"])

    def test_separate_from_draft_day_note(self):
        pick_id = self._draft()[2]["draft_pick_id"]
        self.client.put(f"/api/leagues/1/draft_picks/{pick_id}/notes", json={"notes": "Monitor camp shoulder"})
        self._put(pick_id, "Shoulder was fine")
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        row = conn.execute("SELECT notes, finish_notes FROM draft_picks WHERE draft_pick_id = ?", (pick_id,)).fetchone()
        conn.close()
        self.assertEqual(row, ("Monitor camp shoulder", "Shoulder was fine"))

    def test_unknown_pick_is_404(self):
        self.assertEqual(self._put(999, "x").status_code, 404)


class TestSyncDraftFinish(DraftFinishTestCase):
    def test_runs_sync_for_league(self):
        with patch("ffassistant.ingest.season_points.sync_season_points", return_value=12) as sync:
            resp = self.client.post("/api/leagues/1/draft_finish/sync", json={"season": SEASON})
        self.assertEqual(resp.get_json(), {"rows": 12})
        self.assertEqual(sync.call_args.args[1:], (1, SEASON))

    def test_platform_failure_is_502(self):
        with patch("ffassistant.ingest.season_points.sync_season_points", side_effect=RuntimeError("token expired")):
            resp = self.client.post("/api/leagues/1/draft_finish/sync", json={"season": SEASON})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("token expired", resp.get_json()["description"])

    def test_unknown_league_is_404(self):
        self.assertEqual(self.client.post("/api/leagues/99/draft_finish/sync", json={}).status_code, 404)
