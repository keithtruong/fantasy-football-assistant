-- Fantasy Football Assistant — SQLite schema
-- Source of truth for league settings, players/aliases, rankings, rosters/transactions,
-- and matchup history. See CLAUDE.md "Core architecture" for the design this implements.

PRAGMA foreign_keys = ON;

-- ============================================================
-- League settings
-- ============================================================

-- One row per league. Scoring/roster-construction details live in the
-- child tables below rather than as fixed columns, since both vary a lot
-- across 10 leagues on 3 platforms.
CREATE TABLE IF NOT EXISTS leagues (
    league_id           INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    -- 'manual' is a placeholder league with no platform connector — teams and
    -- roster slots are entered by hand instead of pulled via sync. Meant for
    -- getting the Draft/Grid/Tiers/Rosters tabs usable before a platform
    -- connector is available (e.g. pending API access), not a long-term
    -- substitute for a real connector.
    platform            TEXT NOT NULL CHECK (platform IN ('espn', 'yahoo', 'sleeper', 'manual')),
    platform_league_id  TEXT,
    team_count          INTEGER NOT NULL,
    active              INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes               TEXT
);

-- Scoring rules as key/value pairs (e.g. 'pass_td' -> 4, 'rec' -> 1) so
-- adding a new stat category never requires a schema change.
CREATE TABLE IF NOT EXISTS league_scoring (
    league_id   INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    stat_key    TEXT NOT NULL,
    points      REAL NOT NULL,
    PRIMARY KEY (league_id, stat_key)
);

-- Roster construction: one row per slot type (starters, flex, bench, IR).
-- Sum of counts = total draft rounds. Also what the draft Grid tab's
-- position-count summary checks against to flag "starters filled".
CREATE TABLE IF NOT EXISTS roster_slots (
    league_id   INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    slot_name   TEXT NOT NULL,   -- e.g. 'QB', 'RB', 'WR', 'TE', 'FLEX', 'DST', 'K', 'BENCH', 'IR'
    slot_count  INTEGER NOT NULL,
    PRIMARY KEY (league_id, slot_name)
);

-- Teams within a league (up to 18 per league). `is_mine` flags Keith's
-- own team; `draft_position` is the snake-draft slot used to drive
-- order-based pick entry in the draft tool. `team_name` is owned by the
-- platform sync (overwritten on every resync); `display_name` is Keith's
-- own override (e.g. the owner's actual name) and is never touched by
-- sync — NULL means "just use team_name". `waiver_priority`/`wins`/`losses`/
-- `ties`/`points_for`/`points_against`/`playoff_pct`/`standing` are also
-- platform-owned (refreshed on every resync) — NULL means "not synced since
-- this column existed", not "no waiver system"/"0-0"/"0%". `playoff_pct` is
-- ESPN's own simulation-based playoff-odds percentage and `standing` is
-- ESPN's current tiebreak-resolved playoff seed — both drive the recap's
-- Next Week Preview "playoff bubble"/"close in the standings" tags, rather
-- than this project re-deriving a playoff cutoff and tiebreakers itself.
CREATE TABLE IF NOT EXISTS teams (
    team_id             INTEGER PRIMARY KEY,
    league_id           INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    platform_team_id    TEXT,
    team_name           TEXT NOT NULL,
    display_name        TEXT,
    is_mine             INTEGER NOT NULL DEFAULT 0 CHECK (is_mine IN (0, 1)),
    draft_position      INTEGER,
    waiver_priority     INTEGER,
    wins                INTEGER,
    losses              INTEGER,
    ties                INTEGER,
    points_for          REAL,
    points_against      REAL,
    playoff_pct         REAL,
    standing            INTEGER,
    UNIQUE (league_id, platform_team_id)
);

CREATE INDEX IF NOT EXISTS idx_teams_league ON teams (league_id);

-- ============================================================
-- Players + platform aliases
-- ============================================================

-- Canonical player identity. Everything else (rankings, rosters,
-- transactions) points here, never at a platform-specific name directly.
CREATE TABLE IF NOT EXISTS players (
    player_id   INTEGER PRIMARY KEY,
    full_name   TEXT NOT NULL,
    position    TEXT CHECK (position IN ('QB', 'RB', 'WR', 'TE', 'DST', 'K')),
    nfl_team    TEXT,
    bye_week    INTEGER,
    -- First NFL season, per Sleeper's public player data (years_exp = 0).
    -- Not meaningful for DST rows, which stay 0 (the schema default).
    is_rookie   INTEGER NOT NULL DEFAULT 0 CHECK (is_rookie IN (0, 1))
);

-- Per-platform/per-source name variants, resolved to a canonical player_id
-- via the exact -> suffix-normalized -> manual-override matching pipeline.
-- `source` covers platform connectors ('espn', 'yahoo', 'sleeper') and the
-- generic rankings feed ('rankings_provider' — never name it, see CLAUDE.md).
CREATE TABLE IF NOT EXISTS player_aliases (
    alias_id            INTEGER PRIMARY KEY,
    player_id           INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    source              TEXT NOT NULL,
    source_player_id    TEXT,
    alias_name          TEXT NOT NULL,
    UNIQUE (source, alias_name)
);

CREATE INDEX IF NOT EXISTS idx_player_aliases_player ON player_aliases (player_id);

-- Queue of names the matching pipeline (exact -> suffix-normalized) could
-- not resolve. Reviewed by hand; resolving one inserts the mapping into
-- player_aliases (making it an exact match next time) and clears it here.
CREATE TABLE IF NOT EXISTS unresolved_aliases (
    unresolved_id   INTEGER PRIMARY KEY,
    source          TEXT NOT NULL,
    raw_name        TEXT NOT NULL,
    position_hint   TEXT,
    first_seen_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source, raw_name)
);

-- Weekly player status (injury/suspension/bye), used by the in-season
-- "worst rostered players" list so a missing ranking doesn't silently drop
-- someone who's just unranked that week. Populated from platform roster
-- data once connectors are built — schema slot reserved now per CLAUDE.md
-- "known technical debt" notes.
CREATE TABLE IF NOT EXISTS player_status (
    player_id   INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    season      INTEGER NOT NULL,
    week        INTEGER NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('healthy', 'questionable', 'out', 'ir', 'suspended', 'bye')),
    source      TEXT,
    PRIMARY KEY (player_id, season, week)
);

-- Which team each team plays in a given week, for the in-season "this week's
-- opponent" display. One row per team per week (both sides of a pairing
-- stored separately) so a lookup is a plain WHERE team_id = ?. Populated
-- from platform roster syncs alongside player_status, same "only when a week
-- is given" convention.
-- points_for/points_against are that single week's actual score straight from
-- the platform's own per-matchup total (ESPN's home_score/away_score, Yahoo's
-- team_points, Sleeper's per-roster points) -- NOT the same as teams.points_for,
-- which is season-to-date cumulative. NULL until that week's score is
-- reported (a future/unplayed week, or a connector that hasn't been updated
-- to supply it yet).
CREATE TABLE IF NOT EXISTS weekly_matchups (
    league_id           INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season              INTEGER NOT NULL,
    week                INTEGER NOT NULL,
    team_id             INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    opponent_team_id    INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    points_for          REAL,
    points_against      REAL,
    PRIMARY KEY (league_id, season, week, team_id)
);

-- One row per rostered player per team per week: the fantasy points they
-- scored and the actual lineup slot the owner started them in that week
-- ('QB','RB','WR','TE','FLEX','SUPER_FLEX','DST','K','BENCH','IR', etc. —
-- whatever roster_slots uses for that league, same vocabulary). This is the
-- foundational data the weekly recap reads from: a team's weekly score is
-- SUM(points) WHERE slot_name NOT IN ('BENCH', 'IR'); per-player "top
-- performers" and start/sit-gaffe comparisons read straight off this table;
-- optimal-lineup analysis reruns ffassistant.starters against these same
-- players' points and compares to what was actually started. Full-replace
-- per (league_id, season, week) on each sync, same convention as
-- weekly_matchups above — a box score is only meaningful once that week's
-- games are final, so this is synced on demand for a specific past week,
-- not on every roster refresh.
CREATE TABLE IF NOT EXISTS weekly_box_scores (
    box_score_id    INTEGER PRIMARY KEY,
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    week            INTEGER NOT NULL,
    team_id         INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    slot_name       TEXT NOT NULL,
    points          REAL NOT NULL,
    -- ISO timestamp of this player's NFL game kickoff that week (from ESPN's
    -- own per-week schedule data) and ESPN's pre-game projection for that
    -- week — both nullable since neither existed before this feature and a
    -- bye-week entry has no game_date at all. Together they let the recap
    -- reconstruct a retroactive "score at each checkpoint" (Thu night, Sunday
    -- windows, etc.) and flag over/under-projection performances, without
    -- needing to poll live during the week.
    game_date       TEXT,
    projected_points REAL,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (league_id, season, week, team_id, player_id)
);

CREATE INDEX IF NOT EXISTS idx_weekly_box_scores_lookup ON weekly_box_scores (league_id, season, week);
CREATE INDEX IF NOT EXISTS idx_weekly_box_scores_team ON weekly_box_scores (team_id);

-- One week's actual fantasy points for players nobody in the league rosters
-- (the "waiver wire" pool) — feeds the weekly recap's Waiver Wire Watch.
-- No team_id/slot_name (these players aren't on anyone's roster); a
-- full-replace sync per (league_id, season, week), same convention as
-- weekly_box_scores. See ffassistant.connectors.espn.get_free_agent_scores.
CREATE TABLE IF NOT EXISTS weekly_free_agent_scores (
    free_agent_score_id INTEGER PRIMARY KEY,
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    week            INTEGER NOT NULL,
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    points          REAL NOT NULL,
    -- ESPN's pre-game projection for that week, nullable since it didn't
    -- exist before this feature — lets Waiver Wire Watch flag an outlier
    -- score relative to expectation (see
    -- ffassistant.recap.waiver_wire_difference_makers) instead of just
    -- whoever scored the most raw points.
    projected_points REAL,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (league_id, season, week, player_id)
);

CREATE INDEX IF NOT EXISTS idx_weekly_free_agent_scores_lookup ON weekly_free_agent_scores (league_id, season, week);

-- Weekly snapshot of every team's Yahoo running season-cumulative points_for
-- in a `format = 'guillotine'` league -- see ffassistant.guillotine, which
-- derives each week's actual score as the delta between consecutive
-- snapshots (Yahoo's own per-week rank_week/points_from_chop fields are
-- live/current-week-only, not retroactively queryable, so this project
-- tracks its own history instead). Keyed to the live `leagues` table (not
-- league_history) since it's about every opponent in the platform league,
-- not just Keith's own W-L history record. Full-replace per
-- (league_id, season, week), same convention as weekly_box_scores/
-- weekly_free_agent_scores.
CREATE TABLE IF NOT EXISTS guillotine_team_snapshots (
    league_id               INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season                  INTEGER NOT NULL,
    week                    INTEGER NOT NULL,
    platform_team_id        TEXT NOT NULL,
    team_name               TEXT NOT NULL,
    cumulative_points_for   REAL NOT NULL,
    fetched_at              TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (league_id, season, week, platform_team_id)
);

-- Owner-level personalization for the weekly recap: the name actually safe
-- to publish (some owners don't want their platform-configured display_name
-- used — see John/"JFN" below), plus location/relationship/flavor notes for
-- the Next Week Preview ("brother vs brother", "same city") and general
-- commentary. One row per team, all fields optional except display_nickname
-- (the one thing every recap render needs). sibling_team_id is a
-- self-reference for family pairs; ON DELETE SET NULL rather than CASCADE so
-- deleting one sibling's team doesn't cascade-delete the other's row.
CREATE TABLE IF NOT EXISTS owners (
    team_id             INTEGER PRIMARY KEY REFERENCES teams (team_id) ON DELETE CASCADE,
    real_name           TEXT,
    display_nickname    TEXT NOT NULL,
    other_nicknames     TEXT,
    location            TEXT,
    notes               TEXT,
    sibling_team_id     INTEGER REFERENCES teams (team_id) ON DELETE SET NULL
);

-- Player news headlines, extracted and matched from NBC Sports' "Rotoworld"
-- player-news archive (not the rankings provider, and not subject to its
-- confidentiality rule — a public source). Global per player, not per
-- league/season/week — a full-replace sync like rankings/tiers, deleting and
-- re-inserting whatever the source currently matches to a canonical player.
-- Extraction (headline/analysis/category/etc. out of the scraped page) and
-- the digest below are both done by Claude — see ffassistant/claude_news.py —
-- but matching a name to player_id here stays entirely deterministic, per
-- CLAUDE.md's player-name-matching rule.
CREATE TABLE IF NOT EXISTS player_news (
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    headline        TEXT NOT NULL,
    analysis        TEXT,
    category        TEXT,
    source          TEXT,
    link            TEXT NOT NULL,
    published_at    TEXT,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (player_id, link)
);

-- One short Claude-generated "what's happened in the past few days" digest
-- per player, synthesized from that player's player_news rows above.
-- Full-replaced on every news sync, same as player_news itself.
CREATE TABLE IF NOT EXISTS player_news_digest (
    player_id       INTEGER PRIMARY KEY REFERENCES players (player_id) ON DELETE CASCADE,
    digest          TEXT NOT NULL,
    generated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Every Rotoworld item the real-time news watcher (ffassistant.news_watch)
-- has already seen, keyed by permalink — "is there anything new since the
-- last poll" is just a set difference against this table. player_id is set
-- only when the item's subject is on one of Keith's own rosters; alert_level
-- records how it was triaged ('urgent' = pushed, 'info' = logged only).
-- Rows older than two weeks are pruned on each poll.
CREATE TABLE IF NOT EXISTS news_seen (
    link            TEXT PRIMARY KEY,
    slug            TEXT,
    lead_text       TEXT,
    player_id       INTEGER REFERENCES players (player_id) ON DELETE SET NULL,
    alert_level     TEXT CHECK (alert_level IS NULL OR alert_level IN ('urgent', 'info')),
    first_seen_at   TEXT NOT NULL
);

-- Keith's own manual "target"/"avoid" call on a player, independent of rank —
-- e.g. "shy_away" for injury/contract/scheme concerns rank alone wouldn't
-- capture. Global per player (not per league/season): a personal read on the
-- player, not a per-draft computation like the rank-vs-ADP Reach/Wait tag.
CREATE TABLE IF NOT EXISTS player_manual_tags (
    player_id   INTEGER PRIMARY KEY REFERENCES players (player_id) ON DELETE CASCADE,
    tag         TEXT NOT NULL CHECK (tag IN ('sleeper', 'shy_away'))
);

-- Keith's read on a backfield's touch-share situation — a different axis from
-- player_manual_tags' target/avoid call (a player can be both e.g. "Shy-away"
-- and "Committee" at once), so it's a separate table rather than an extra
-- value on that one. 'one_injury_away' marks a backup who'd inherit
-- bellcow/near-bellcow work if the starter ahead of them got hurt.
CREATE TABLE IF NOT EXISTS player_role_tags (
    player_id   INTEGER PRIMARY KEY REFERENCES players (player_id) ON DELETE CASCADE,
    tag         TEXT NOT NULL CHECK (tag IN ('bellcow', 'committee', 'one_injury_away'))
);

-- ============================================================
-- Season calendar
-- ============================================================

-- One row per season: the date week 1 begins, used to compute "current NFL
-- week" (ffassistant/season.py) for scheduled/on-demand in-season refreshes.
-- Keith sets this once per year — see CLAUDE.md's year-over-year maintenance
-- checklist.
CREATE TABLE IF NOT EXISTS season_settings (
    season              INTEGER PRIMARY KEY,
    week1_start_date    TEXT NOT NULL  -- ISO date (YYYY-MM-DD), the Tuesday week 1 begins
);

-- ============================================================
-- NFL team reference data (static, one-time-per-season imports)
-- ============================================================

-- Bye week per NFL team. Team-level, not player-level — joined via players.nfl_team
-- rather than duplicated onto every player row.
CREATE TABLE IF NOT EXISTS nfl_team_byes (
    season      INTEGER NOT NULL,
    team        TEXT NOT NULL,
    bye_week    INTEGER NOT NULL,
    PRIMARY KEY (season, team)
);

-- Playoff strength-of-schedule (weeks 15-17), derived from de-vigged win-total
-- O/U lines: each team's score is the average implied-win-value of its three
-- playoff-week opponents. See DECISIONS.md for the full methodology.
CREATE TABLE IF NOT EXISTS nfl_team_playoff_sos (
    season                      INTEGER NOT NULL,
    team                        TEXT NOT NULL,
    own_implied_wins            REAL,
    wk15_opp                    TEXT,
    wk15_opp_wins               REAL,
    wk16_opp                    TEXT,
    wk16_opp_wins               REAL,
    wk17_opp                    TEXT,
    wk17_opp_wins               REAL,
    playoff_sos_avg_opp_wins    REAL,
    sos_rank                    INTEGER,
    PRIMARY KEY (season, team)
);

-- Average implied team total (a proxy for offense quality), derived from
-- game-line odds the same way nfl_team_playoff_sos is — see DECISIONS.md.
-- offense_rank is precomputed in the source CSV (1 = highest-scoring
-- offense among all 32 teams), same convention as sos_rank above, so the
-- Draft tab's Good/Bad Offense tag doesn't need a separate read-time pass.
CREATE TABLE IF NOT EXISTS nfl_team_implied_totals (
    season                  INTEGER NOT NULL,
    team                    TEXT NOT NULL,
    implied_tt_full         REAL,   -- weeks 1-17 average
    implied_tt_reg          REAL,   -- weeks 1-14 (best ball regular season)
    implied_tt_playoffs     REAL,   -- weeks 15-17 (fantasy playoffs)
    offense_rank            INTEGER,
    PRIMARY KEY (season, team)
);

-- Full-season opponent schedule (weeks 1-17), one row per team per week it
-- plays — bye weeks have no row here (join nfl_team_byes for that). Opponent
-- difficulty is derived at read time from nfl_team_playoff_sos.own_implied_wins
-- rather than stored here, since it's the same win-total value regardless of
-- which week's matchup you're looking at.
CREATE TABLE IF NOT EXISTS nfl_team_schedule (
    season      INTEGER NOT NULL,
    team        TEXT NOT NULL,
    week        INTEGER NOT NULL,
    opponent    TEXT NOT NULL,
    is_home     INTEGER NOT NULL CHECK (is_home IN (0, 1)),
    PRIMARY KEY (season, team, week)
);

-- ============================================================
-- Rankings (draft / weekly / rest-of-season + editorial waiver suggestions)
-- ============================================================

-- Numeric rankings tables. One row per player per ranking snapshot.
-- `ranking_type` distinguishes draft-season ADP-style rankings from
-- in-season weekly and rest-of-season rankings.
CREATE TABLE IF NOT EXISTS rankings (
    ranking_id      INTEGER PRIMARY KEY,
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    ranking_type    TEXT NOT NULL CHECK (ranking_type IN ('draft', 'weekly', 'ros')),
    season          INTEGER NOT NULL,
    week            INTEGER,   -- NULL for 'draft' and 'ros', set for 'weekly'
    scoring_format  TEXT,      -- full_ppr/half_ppr/non_ppr/superflex — meaningful for every ranking_type
    rank            INTEGER,
    tier            INTEGER,
    adp             REAL,      -- only meaningful for ranking_type = 'draft'
    list_type       TEXT,      -- NULL for the standard per-position list; 'flex' (RB/WR/TE combined) or
                                -- 'superflex' (QB/RB/WR/TE combined) for weekly's two cross-position lists,
                                -- which share the same (player_id, ranking_type, season, week, scoring_format)
                                -- key space as the six standard position rows — see ffassistant.starters
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_rankings_lookup ON rankings (ranking_type, season, week);
CREATE INDEX IF NOT EXISTS idx_rankings_player ON rankings (player_id);

-- Editorial "waiver wire" suggestion content — a written recommendation
-- list, distinct from the numeric rankings tables above. Supports the
-- Tuesday pre-refresh waiver-prep step. `raw_name` is kept alongside the
-- resolved player_id for traceability when name-matching is uncertain.
CREATE TABLE IF NOT EXISTS waiver_suggestions (
    suggestion_id   INTEGER PRIMARY KEY,
    player_id       INTEGER REFERENCES players (player_id) ON DELETE SET NULL,
    raw_name        TEXT NOT NULL,
    season          INTEGER NOT NULL,
    week            INTEGER NOT NULL,
    note            TEXT,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_waiver_suggestions_lookup ON waiver_suggestions (season, week);

-- ============================================================
-- Rosters / transactions
-- ============================================================

-- Draft picks, one row per pick. Doubles as the Grid tab's team x round
-- board and drives order-based pick entry (round/pick_number come from
-- team_count + draft_position, not chosen per pick).
CREATE TABLE IF NOT EXISTS draft_picks (
    draft_pick_id   INTEGER PRIMARY KEY,
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    round           INTEGER NOT NULL,
    pick_number     INTEGER NOT NULL,   -- overall pick number for the draft
    team_id         INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    player_id       INTEGER REFERENCES players (player_id) ON DELETE SET NULL,
    picked_at       TEXT NOT NULL DEFAULT (datetime('now')),
    -- Keith's own freeform note on this pick, for post-draft review (e.g. "hurt
    -- shoulder in camp, monitor"). Never touched by any sync.
    notes           TEXT,
    -- Keith's own end-of-season verdict on this pick, set by hand on the
    -- Draft vs. Finish tab. Never touched by any sync.
    outcome         TEXT CHECK (outcome IS NULL OR outcome IN ('boom', 'bust')),
    -- Keith's own end-of-season note on this pick (Draft vs. Finish tab),
    -- kept apart from the draft-day `notes` above. Never touched by any sync.
    finish_notes    TEXT,
    UNIQUE (league_id, season, pick_number)
);

CREATE INDEX IF NOT EXISTS idx_draft_picks_league_season ON draft_picks (league_id, season);

-- Each player's season fantasy points (weeks 1-17) in one league's own
-- scoring, read from that league's platform — the "actual finish" side of
-- the Draft vs. Finish tab. Covers a pool of the top players at each
-- position, not just drafted ones, since a finish rank means "Nth among
-- everyone at the position". player_id is nullable: a pool player whose
-- platform name doesn't match a canonical player still counts toward
-- everyone else's rank. games_played is nullable where the platform has no
-- reliable count. Full-replace per (league_id, season) on each sync.
CREATE TABLE IF NOT EXISTS league_season_points (
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    platform_name   TEXT NOT NULL,
    position        TEXT NOT NULL,
    nfl_team        TEXT,
    player_id       INTEGER REFERENCES players (player_id) ON DELETE SET NULL,
    points          REAL NOT NULL,
    games_played    INTEGER,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (league_id, season, platform_name, position)
);

-- Marks a league/season's draft as "done" for post-draft analysis purposes,
-- and records which scoring_format's rankings were frozen into
-- draft_analysis_snapshots below (rankings are scoring-format-specific, and a
-- league's active format at draft time isn't otherwise recorded anywhere).
CREATE TABLE IF NOT EXISTS draft_completions (
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    scoring_format  TEXT NOT NULL,
    completed_at    TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (league_id, season)
);

-- Freezes the draft rankings pool at the moment a draft is marked complete.
-- The live `rankings` table is a full-replace sync (see rankings ingest) —
-- without a snapshot, a future refresh would silently change what "expected
-- pick" meant for a draft that already happened. Not meant for direct
-- display, just the frozen inputs post-draft comparisons are computed from.
CREATE TABLE IF NOT EXISTS draft_analysis_snapshots (
    league_id       INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    season          INTEGER NOT NULL,
    scoring_format  TEXT NOT NULL,
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    rank            INTEGER,
    tier            INTEGER,
    adp             REAL,
    PRIMARY KEY (league_id, season, player_id)
);

-- Current roster membership snapshot — who's on which team right now.
CREATE TABLE IF NOT EXISTS roster_spots (
    roster_spot_id  INTEGER PRIMARY KEY,
    team_id         INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    player_id       INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    -- The platform's own real current lineup slot for this player, collapsed
    -- to three states (not the full roster_slots vocabulary — a caller
    -- wanting "started or not" doesn't care whether it was QB/RB/FLEX/etc.):
    -- ESPN's lineupSlot, Yahoo's selected_position, Sleeper's starters/
    -- reserve lists. Refreshed on every roster resync, same as
    -- acquired_via/injury status; NULL until the first sync since this
    -- column existed, or for a 'manual' platform league with no live data.
    -- Feeds the Exposure page's Weekly Starters section.
    roster_status   TEXT CHECK (roster_status IS NULL OR roster_status IN ('starter', 'bench', 'ir')),
    -- NULL when a full roster sync can't tell provenance apart from prior state
    acquired_via    TEXT CHECK (acquired_via IS NULL OR acquired_via IN ('draft', 'waiver', 'trade', 'free_agent')),
    added_at        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (team_id, player_id)
);

CREATE INDEX IF NOT EXISTS idx_roster_spots_team ON roster_spots (team_id);
CREATE INDEX IF NOT EXISTS idx_roster_spots_player ON roster_spots (player_id);

-- Waiver/trade transaction log (post-draft roster moves). `related_player_id`
-- covers trades (the player sent back the other way) and waiver drops.
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id      INTEGER PRIMARY KEY,
    league_id           INTEGER NOT NULL REFERENCES leagues (league_id) ON DELETE CASCADE,
    team_id             INTEGER NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
    player_id           INTEGER NOT NULL REFERENCES players (player_id) ON DELETE CASCADE,
    related_player_id   INTEGER REFERENCES players (player_id) ON DELETE SET NULL,
    transaction_type    TEXT NOT NULL CHECK (transaction_type IN ('add', 'drop', 'trade')),
    season              INTEGER NOT NULL,
    week                INTEGER,
    transaction_date    TEXT NOT NULL DEFAULT (datetime('now')),
    notes               TEXT
);

CREATE INDEX IF NOT EXISTS idx_transactions_league_season ON transactions (league_id, season);

-- ============================================================
-- Matchup history (W-L tracking)
-- ============================================================

-- Stable identity for a real-world league across many seasons, independent of
-- the live `leagues` table (which gets recreated/re-synced each year as
-- platform league IDs churn, especially Yahoo's). W-L history must survive
-- that churn, so it never references `leagues`/`teams` at all — same idea as
-- separating a canonical player identity from churn-prone platform aliases.
-- `format` picks which weekly-results table/view a league reads:
-- 'head_to_head' (the default -- opponent-based W/L, see `matchups` below) or
-- 'guillotine' (survivor-elimination -- see `guillotine_weeks` below). Kept on
-- league_history rather than the live `leagues` table since it's a property
-- of the real-world league across years, not of a given season's platform
-- sync.
CREATE TABLE IF NOT EXISTS league_history (
    league_history_id   INTEGER PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    active              INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    format              TEXT NOT NULL DEFAULT 'head_to_head' CHECK (format IN ('head_to_head', 'guillotine'))
);

-- Per-season league facts: buy-in/payout/finish and W-L record. Year-scoped
-- (dues and payouts can change year to year even for the same league) and
-- keyed off `league_history`, not the live `leagues` table, for the same
-- churn-resistance reason as `matchups` below.
CREATE TABLE IF NOT EXISTS league_seasons (
    league_season_id    INTEGER PRIMARY KEY,
    league_history_id   INTEGER NOT NULL REFERENCES league_history (league_history_id) ON DELETE CASCADE,
    season              INTEGER NOT NULL,
    wins                INTEGER NOT NULL DEFAULT 0,
    losses              INTEGER NOT NULL DEFAULT 0,
    ties                INTEGER NOT NULL DEFAULT 0,
    buy_in              REAL,
    max_payout          REAL,
    actual_payout       REAL,
    finish_position     INTEGER,
    UNIQUE (league_history_id, season)
);

-- One row per week per league-history entry — matches the legacy per-year
-- "Results" sheet (league, week, PF, PA, differential, playoff round) and
-- feeds the Games/Weekly/Close-games W-L views directly. No opponent
-- identity: the legacy data never tracked it, and there's only ever one row
-- per league-history per week (this is always "my" result), never per team.
CREATE TABLE IF NOT EXISTS matchups (
    matchup_id          INTEGER PRIMARY KEY,
    league_history_id   INTEGER NOT NULL REFERENCES league_history (league_history_id) ON DELETE CASCADE,
    season              INTEGER NOT NULL,
    week                INTEGER NOT NULL,
    points_for          REAL NOT NULL,
    points_against      REAL NOT NULL,
    outcome             TEXT NOT NULL CHECK (outcome IN ('W', 'L', 'T')),
    playoff_round       TEXT CHECK (playoff_round IN ('semifinal', 'final', 'third_place')),
    UNIQUE (league_history_id, season, week)
);

CREATE INDEX IF NOT EXISTS idx_matchups_season_week ON matchups (season, week);
CREATE INDEX IF NOT EXISTS idx_matchups_league_season ON matchups (league_history_id, season);

-- One row per week for a `format = 'guillotine'` league_history entry --
-- survivor-elimination has no opponent/outcome to record, so it gets its own
-- shape instead of overloading `matchups` (whose outcome/points_against mean
-- something different) and its own totals: `rank`/`remaining_count` are "3rd
-- of 10 left" for that week, `eliminated_points` is the score of whoever got
-- cut that week (not an opponent's score). Kept out of every Games/Weekly/
-- Close-games/All-Time aggregate above by simply never being read by them.
CREATE TABLE IF NOT EXISTS guillotine_weeks (
    guillotine_week_id  INTEGER PRIMARY KEY,
    league_history_id   INTEGER NOT NULL REFERENCES league_history (league_history_id) ON DELETE CASCADE,
    season              INTEGER NOT NULL,
    week                INTEGER NOT NULL,
    points_for          REAL NOT NULL,
    eliminated_points   REAL NOT NULL,
    rank                INTEGER NOT NULL,
    remaining_count     INTEGER NOT NULL,
    UNIQUE (league_history_id, season, week)
);

CREATE INDEX IF NOT EXISTS idx_guillotine_weeks_season_week ON guillotine_weeks (season, week);
CREATE INDEX IF NOT EXISTS idx_guillotine_weeks_league_season ON guillotine_weeks (league_history_id, season);
