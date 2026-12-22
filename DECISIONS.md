# Decision Journal

A running log of key decisions on the Fantasy Football Assistant project — what was decided, why, and what alternatives were considered. Kept for two reasons: to keep the project coherent as it grows, and to give portfolio reviewers a window into the thinking behind the build.

Newest entries at the top.

---

## 2026-12-22 — Draft vs. Finish: exact league scoring from each platform

**Context:** With the season nearly over, Keith wanted a follow-up to the Post-Draft tab: where each pick was drafted at his position against where he actually finished, plus his own boom/bust marks.

**Decision — "drafted as" is the league's own position order, "finished" is rank among everyone.** RB3 means the third RB this league took. The finish is his rank by season points among every player at the position, drafted or not, so a waiver-wire breakout pushes drafted players down the way it should. Both total-points and per-game finishes are shown (Keith's call), with per-game ranks limited to players with at least half the most games played, so a two-game player can't finish RB1. Weeks 1-17 count; week 18 is left out.

**Decision — each league's exact scoring, not a shared approximation.** Two of the nine drafts use custom scoring (yardage and long-TD bonuses). One shared source (Sleeper's standard PPR/half/standard points) would have been a single connector, but those two leagues would only be approximately right. Keith chose exact. Each platform got there differently: ESPN's player list sorted by season points carries per-week league-scored points; Yahoo's does too, but only through the league-scoped path and only as a season total, so week 18 is subtracted once played and games played come from Sleeper's weekly stats; Sleeper league points are computed from its raw weekly stats with the league's own scoring settings, verified against Sleeper's own per-player numbers for a full week (188 of 188 matched). Whole sync runs in about 7 seconds per league.

**Decision — boom/bust are manual marks, and the only thing that colors a cell.** The change numbers stay neutral gray, and a boom or bust tints the cell background, not the text, since the position colors already use green and red.

**Decision — season notes are their own field.** Each pick gets a notes box like Post-Draft's, but stored separately (`finish_notes`) rather than reusing the draft-day note. The two answer different questions (what Keith thought on draft day vs. how it actually went), and sharing one field would mean an end-of-season note overwrites the draft-day reasoning it's meant to be read against.

---

## 2026-10-13 — Cloud watchdog for the desktop automation

**Context:** Every automated job runs on the desktop and leaves a heartbeat, but nothing on the desktop can report that the desktop itself stopped (asleep, off, Task Scheduler not firing). That failure would look exactly like a quiet news day.

**Decision — the check is code, the cloud only runs it.** The health rules live in `ffassistant/ops_check.py` (pure, clock-injected, 13 tests), executed by `scripts/ops_check.py` on the desktop through the device link. Each cloud run is one command and a one-line result, so a run that finds nothing costs almost nothing, and the rules are testable instead of living in a prompt.

**Rules:** news watcher stale (>45 min during the day) or erroring; Tuesday recap prep missing or failed after 9am; in-season refresh stale (>4 days) once it has ever reported; player digests that missed a scheduled digest run (2h grace) after a newer request, or written empty; Rotoworld extraction older than 3 days. Each problem has a stable key: it alerts when a problem appears, stays quiet while it persists, and sends a "recovered" note when it clears.

**Revision (2026-12-05) — digest staleness is schedule-aware.** The first rule compared the two files' ages ("request more than 30h newer than digests"). That alarmed every weekend: there's no Friday/Saturday digest run, and any app refresh rewrote the request file even with no new news. Now the rule finds the first scheduled digest run after the request was written and flags only if that run plus 2h has passed without new digests. The schedule is hardcoded in `ffassistant/ops_check.py` (`DIGEST_RUN_SLOTS`) to mirror the cloud tasks. Separately, the refresh only rewrites `player_digest_request.json` when its player list actually changed, so its mtime means "new work," not "a refresh ran."

**Cadence:** every 3 hours through the day, plus hourly during the windows where a dead news watcher costs the most (Sunday morning, Monday and Thursday evenings, plus the Sunday-night slate). That's a compromise between catching outages and the plan cost of a Claude session per check.

**Desktop-down path:** when the desktop can't be reached, the cloud run can't use the desktop's alerts bot (its id lives in the desktop's `.env`), so the run's own push notification carries the alert. **Open question:** these tasks are bound to the desktop, and it's not yet verified whether the platform still starts a run (so it can report "unreachable") when that computer is offline, or skips it. Needs a deliberate test with the desktop asleep during a scheduled run.

**Found while building:** the in-season refresh hasn't written a heartbeat since heartbeats were added on 10/10, and its log's last entry is Saturday 10/10. Either it isn't scheduled that early in the week or it isn't running; the watchdog starts checking it as soon as it reports once.

---

## 2026-10-13 — Weekly TAMS recap: chained after the data sync, approval before anything reaches the league

**Context:** Only the Tuesday data sync was scheduled; the recap (narratives, render, publish, GroupMe post) was still a manual session each week. Keith asked for the recap to run automatically once the data is in.

**Found while building it:** `sync_week_results` defaults to the week that just ended (`smart_current_week() - 1`), while `prepare_weekly_recap` defaults to the current week. That's right for a mid-week manual run but wrong on a Tuesday, when the current week hasn't been played. Run back to back with no arguments, they'd build a brief for an unplayed week. Fixed with `scripts/weekly_recap_prep.py`, which resolves the week once and passes it explicitly to both; the existing Tuesday task now runs it.

**Decision — chain by state, not by trigger.** The desktop can't trigger a cloud task directly, so the cloud task (hourly Tuesday 8:59-11:59) reads two things: the `recap_prep` heartbeat in `ops_status.json` and a per-week stage file (`brief_ready -> drafted -> published`). It drafts only when the stage is `brief_ready`, stays quiet while the desktop hasn't run yet, alerts Keith if the prep failed or never ran by the last firing, and never redrafts or re-alerts once a week is `drafted`. Stages only move forward, so a rerun of the sync can't reopen a recap that's already gone out.

**Decision — approval gate before publishing, not before posting.** The recap hub page is shared by link and updates are live immediately, so adding a week to it *is* publishing to the league. The gate therefore sits before the page update: the task renders locally, sends Keith the preview in its own session plus an alert to his private GroupMe, and only after he approves there does it update the hub and post the link to TAMS.

**Supporting script:** `scripts/recap_injury_scan.py` turns the required injury check into a short reading list (Rotoworld items since the week started, matched to featured players by the item's lead, filtered to real injury language or Rotoworld's "(ankle)" status tags). First version matched words like "back" and flagged nearly every game note; tightened before use. It gathers only; deciding what belongs in a narrative stays with the writer.

---

## 2026-10-10 — Ops layer: run log, real-time news watcher, desktop/cloud split

**Context:** Keith wanted the assistant to react to news faster and to keep an eye on its own scheduled work, without it taking actions for him (he sets lineups himself). The list: push alerts for important player news, a heads-up when the rankings provider's weekly rankings land on Tuesday/Wednesday, notable add/drops across leagues, orchestrating the weekly TAMS recap to GroupMe, verifying the scheduled news runs actually did something, and one digestible status view of all of it.

**Decision — mostly not agents.** Five of the six are read-and-notify jobs whose logic is deterministic: "is there anything new since last time, and does it involve my players?" Those are plain scheduled code. Claude stays where it adds judgment or prose (the TAMS write-up, digest synthesis), consistent with the project's token-efficiency principle and its rule that name matching is never LLM-based. Nothing here writes to a platform, so the advisory-only scope boundary is unchanged.

**Decision — split by what each side is good at.** The desktop (native Windows scheduled tasks) does everything that polls or needs local data — rosters, credentials, the gitignored rankings config — at a 5-minute cadence for free. The cloud (Claude scheduled tasks, hourly at most) does what the desktop structurally can't: notice that the desktop itself is down (a local watchdog dies with the machine it watches), host a status page readable from a phone, and write prose. The two sides meet at one file, `data/ops_status.json`; the cloud never opens the SQLite database, which also sidesteps the network-mount locking problem.

**Built first: the run log (`ffassistant/run_log.py`).** Every job records one heartbeat per run — status (ok/skipped/error), item count, note, error — to an append-only `data/run_log.jsonl` plus an atomically rewritten per-job snapshot, `data/ops_status.json`, which also keeps each job's last *successful* run time. The motivating case: the scheduled digest runs all reported "succeeded" while finishing in ~5 seconds, i.e. a run's status said it fired, not that it worked. Item counts and notes make "ran, nothing new" distinguishable from "ran, silently broken." Wired into the in-season refresh and week-results sync entry points (at `__main__`, so unit tests calling `main()` never write real log files).

**Built second: the real-time Rotoworld watcher (`ffassistant/news_watch.py`, `scripts/watch_news.py`).** The existing news pipeline is batch — a scheduled Claude task extracts pages 1-3 and the sync full-replaces — which can't run every few minutes without real cost. The watcher is LLM-free end to end:
- *Change detection:* every archive item carries a `data-share-url` permalink (already the pipeline's dedupe key). A poll diffs page 1's permalinks against a `news_seen` table; nothing new costs one HTTP request. If every item on a page is new, it pages further (up to 5) so a pre-kickoff burst isn't missed. Items are isolated by a generic DOM walk (largest ancestor holding exactly one permalink), not NBC class names, in keeping with the connector's resilience goal. Zero permalinks on page 1 raises an error rather than reading as "quiet."
- *Matching:* each item's text leads with its subject player's name, matched by normalized-prefix against Keith's own rostered players (`teams.is_mine`) with the existing `normalize()`. Only the subject is matched — the item block also contains a related-stories strip naming other players, which would otherwise produce false hits.
- *Triage:* the permalink slug is a slugified headline, so keyword phrases on it ("ruled out", "injured reserve", "traded", "status tbd", "likely starts", ...) mark an item urgent; everything else about his players is logged as info. Tuned once against live data (a "Bagent likely starts" item about a rostered QB initially scored as info).
- *Cadence:* the Windows task fires every 5 minutes; the script decides per firing — every time in pre-slate windows (Thu night, Sunday morning/afternoon/night, Monday night), every ~25 minutes otherwise, never overnight — so the schedule lives in code, not in Task Scheduler triggers. Launched via `pythonw` so it doesn't flash a console window every 5 minutes. The first-ever run only seeds `news_seen`, so a backlog doesn't arrive as a burst of alerts.

**Alerts go through one seam (`ffassistant/notify.py`)**, pushed via a GroupMe bot in a private group with only Keith in it. Chosen over ntfy and Pushover: least new setup (the GroupMe connector already existed), free, and GroupMe's host was already on the cloud sandbox's network allowlist, so the future cloud watchdog can use the same channel without an allowlist change. Accepted tradeoff: no priority levels or Do Not Disturb bypass. The real risk was misrouting — the existing connector falls back to the TAMS league bot when given no bot id — so alerts use their own `GROUPME_ALERTS_BOT_ID`, are never sent without it, and are refused if it equals the TAMS bot id. A failed push marks the run as an error in the run log rather than disappearing.

**Registration gotcha:** the first Task Scheduler registration (`schtasks /TR`) silently failed with "file not found" — schtasks turns `'` into `"` inside /TR, and the repo folder name contains an apostrophe. Re-registered via PowerShell (`Register-ScheduledTask`) running `pythonw -m scripts.watch_news` with the repo as working directory, which needs no quoted path. Caught by the run log itself: the manual run left a heartbeat, the scheduled firings didn't.

**Still to build, in order:** cloud watchdog (stale heartbeat or unreachable desktop -> push), status page, rankings-updated and notable add/drop checks, TAMS recap orchestration with approve-before-post.

---

## 2026-09-22 — Fixed W-L autofill using season-cumulative points instead of that week's score

**Context:** Ran `scripts/autofill_wl.py --week 2` to fill in week 2's W-L results; Keith flagged the scores as obviously too high for a single week.

**Found:** `autofill_from_platform_sync()` read `teams.points_for`/`points_against`, which all three connectors populate from the platform's season-to-date standings (explicitly documented as such in Yahoo's `get_teams()` docstring) — not that specific week's score. So every autofilled week was actually being stamped with the running season total. Notably, this wasn't just cosmetically wrong: BC2's week 2 outcome flipped from W to L once corrected, meaning the bad data would have shown Keith winning a matchup he actually lost. The Guillotine league already had the right instinct for this exact class of problem (snapshotting cumulative totals and deriving a week's score as the delta against the prior week) but that pattern was never applied to the ordinary head-to-head leagues.

**Fix:** rather than a delta (which drifts if a week's sync is ever skipped), pulled the real per-week score directly from each platform's own matchup-level data, confirmed live against all three before committing: ESPN's `scoreboard()` matchup objects expose `home_score`/`away_score`; Yahoo's raw `matchups()` response carries `team_points.total` (`coverage_type: 'week'`) alongside each `team_id`, in the same order; Sleeper's `/matchups/{week}` rows already report a single week's `points` natively. `weekly_matchups` gained `points_for`/`points_against` columns, all three ingest modules' `get_matchups()` now return them, and `autofill_from_platform_sync()` reads from there instead of `teams`.

**Practical effect:** re-ran week 2 after the fix — every league's score is now a plausible single-week total, and BC2 correctly shows as a loss. Added connector-level tests for the new score extraction (mocking each platform's real response shape) plus a migration test, since this table shape hadn't been unit-tested at all before.

---

## 2026-09-19 — Weekly Starters added to the Exposure page

**Context:** Keith wanted a quick weekly read on who to root for/against — his own actual starters, his current-week opponents' collective starters, and which NFL teams don't touch any of his matchups that week.

**Gap:** none of the three platform connectors captured actual starter/bench/IR status at all — only roster membership. Checked each platform directly and confirmed all three already fetch it, just discarded: ESPN's `Player.lineupSlot` on `team.roster`, Yahoo's `selected_position` on `Team.roster()`, and Sleeper's per-roster `starters`/`reserve` id lists (no per-player slot field there — cross-referenced against the roster's full player list instead).

**Design:** added `roster_spots.roster_status` (starter/bench/ir), refreshed on every roster resync like the rest of that snapshot. New `GET /api/exposure/starters` aggregates Keith's own current starters and, separately, his current-week opponents' starters across every active league, resolving the week itself via `smart_current_week()` since Exposure has no week selector. A Guillotine league has no single weekly opponent, so it only ever feeds the "mine" side. The NFL-team breakdown puts both sides on one card instead of two grids to cross-reference, tagged `root_for` (only his), `root_against` (only an opponent's), or `mixed` (both — e.g. he and an opponent, in different leagues, both start a player from the same team).

**Iterated on Keith's feedback:** moved the weekly sections above the season-long Player/NFL Team Exposure sections; added the team-card view (it originally only had the position-based columns); and added two quick-scan summaries — non-K/DST starters in play for 3+ leagues on either side, and a Root For/Root Against/Not Moving the Needle breakdown of the team grid — both computed client-side from data the endpoint already returns, no extra queries needed.

**Practical effect:** verified end-to-end against live rosters across all three platforms and in the browser before shipping.

---

## 2026-09-15 — Fixed ROS rankings ingestion (never actually verified against the real page)

**Context:** Keith flagged that the rankings provider's new Rest-of-Season Top 150 was out and asked whether the tool was ready to ingest it.

**Found:** `get_ros_rankings()` had never been live-tested — it was built as a guess, copying the draft Top-300's field names and its 4-URL-per-format config shape. Fetching the real page directly showed both assumptions were wrong: the actual fields are `rank`/`posRank` (no `adp`), and ROS is only published in two flavors — half-PPR and half-PPR-superflex (2-QB) — embedded together in a *single* fetch and distinguished by a `site` field, not four separate URLs like the draft board.

**Fix:** rewrote the connector against the real shape, collapsed `.rankings_config.json`'s `ros_urls` (4 keys) to one `ros_url`, and added `derive_ros_scoring_format()` — superflex only for a league with a SUPER_FLEX roster slot, half_ppr for every other league regardless of its own actual reception scoring, since the provider doesn't publish that finer PPR granularity for ROS at all. Also found and fixed a second, more serious bug while at it: the in-season Rest-of-Season *display* itself (not just the sync) was asking for the draft board's full four-way format — it would have shown an empty list for every non-superflex league even after a successful sync.

**Practical effect:** verified live — 150 players synced per format with zero new unmatched names, and the in-season ROS view confirmed correctly differentiated (e.g. a much higher QB rank in the superflex league than everywhere else).

---

## 2026-09-15 — league_seasons' W/L/T kept in sync with matchups automatically

**Context:** Keith wanted the Leagues tab (buy-in/max/actual/finish + season W/L/T) populated for 2026's 9 active leagues, with current win totals.

**Gap:** `league_seasons` (which the Leagues tab and All-Time rollup read from) is a separate table from `matchups` (which Games/Weekly/Close-Games read from and which the weekly autofill already keeps current) — nothing kept the two in sync, so `league_seasons` would go stale the moment a new week's results landed.

**Fix:** `sync_league_season_record()` sums `matchups`' outcomes for a league/season and upserts just wins/losses/ties into `league_seasons`, leaving buy_in/max_payout/actual_payout/finish_position untouched — creating the row on first sync (those columns start NULL) or updating in place. A Guillotine-format league has no `matchups` rows at all, so this naturally lands at 0/0/0 with no format-specific branching needed. Wired into `scripts/autofill_wl.py`'s weekly run so the Leagues tab never needs a separate manual step.

**Practical effect:** buy-in/max payout for all 9 leagues entered by hand once (season-stable, low-frequency, per the original W-L tracker design); actual payout/finish position stay manual at year-end, same as always.

---

## 2026-09-15 — Guillotine (survivor-elimination) league W-L tracking + weekly automation

**Context:** the Guillotine league (lowest scorer eliminated each week, not head-to-head) had no weekly result tracking at all — the legacy spreadsheet import and every existing autofill path skip it outright, since `matchups`' `outcome`/`points_against` columns mean something specific to a head-to-head record that doesn't exist here.

**Data model:** added a `league_history.format` flag plus dedicated `guillotine_weeks` (rank/remaining-count/eliminated-points per week) and `guillotine_team_snapshots` tables, instead of overloading `matchups` with a different meaning behind the same columns. Every existing aggregate (Weekly, Close Games, All-Time) needs zero Guillotine-awareness as a result — they simply never read the new tables.

**Automation:** Yahoo's own per-team `rank_week`/`points_from_chop` fields on `standings()` looked purpose-built for this, but turned out to be live/current-week-only when checked directly — there's no `week` parameter, and `current_week()` had already advanced past a just-finished week by the time those fields would reflect it (confirmed both flat 0.00 the morning after a week closed). `points_for` itself is reliable, though (checked against a real result), so `ffassistant/guillotine.py` instead snapshots every team's cumulative `points_for` weekly and derives that week's real score/rank/eliminated-team as the delta against the prior snapshot — tracking who's still alive itself rather than trusting Yahoo's own standings list to shrink (it was still listing an already-eliminated team's full field a day after that team was cut).

**Practical effect:** wired into `scripts/autofill_wl.py`'s weekly run alongside the head-to-head autofill; verified against the real league (rank 9 of 18, exact point totals matching what Keith reported by hand).

---

## 2026-09-15 — Scheduled tasks need S4U logon, not Interactive, to survive a reboot

**Context:** a one-time task set to autofill W-L data at 4am never ran. Windows Update rebooted the machine at 2:29am — the reboot itself completed fine, but the task was registered with `LogonType = InteractiveToken`, which only launches inside an active desktop session. With nobody logged back in before the task's 6am window closed, Task Scheduler never got a session to launch it in, and being one-time, that window was gone for good.

**Fix:** re-registered the recurring "FF Assistant In-Season Refresh" task, and created the new recurring "FF Assistant WL Autofill" and "FF Assistant Week Results Sync" tasks, all with `LogonType = S4U` ("run whether user is logged on or not") instead. Registering S4U requires Windows admin elevation, which a Claude Code shell can't grant itself — Keith ran the registration commands himself in an elevated PowerShell window.

**Practical effect:** any future scheduled task in this project should register S4U from the start rather than defaulting to Interactive, so a Windows Update reboot (or any reboot) can't strand it again.

---

## 2026-09-15 — ESPN syncs run on native Windows Task Scheduler, not through a Claude session

**Context:** Following the GroupMe Capabilities fix below, tried the same approach for ESPN — Keith added `lm-api-reads.fantasy.espn.com` and `site.api.espn.com` to the same Claude Capabilities allowlist and restarted. Network access was confirmed genuinely open (a direct call returned a real ESPN API response — a proper JSON 404 for a bad path — not a proxy block, distinguishing it from the earlier connection-refused failures), and a real `sync_box_scores` call for TAMS week 1 got far enough to pull actual player data back from ESPN.

**But that same test run hit a second, unrelated problem:** partway through writing the synced data, SQLite raised a "disk I/O error" and left a stuck `data/ffassistant.db-journal` file that blocked all DB access (even reads) through the device link — consistent with the connected folder's network mount not fully supporting the file-locking SQLite needs mid-write, the same class of issue already noted here for git's `.git/index.lock`. Recovery: opening the database file *natively* (Keith running `scripts/check_db_health.py`/`.bat` directly on his machine, not through the Claude folder link) let SQLite auto-roll-back the stuck journal on its own — confirming the mount was the problem, not real corruption. Verified afterward: `PRAGMA integrity_check` returns `ok`, the journal file is gone, and week 1's box scores are complete across all 12 teams (no data lost from the interrupted run — most of it had already landed via earlier interim commits inside `resolve_or_create_player`).

**Conclusion — a live Claude session isn't actually the right way to run ESPN syncs, even now that the network path works:** the device-link mount's write reliability is the real limiter, not ESPN network access. The existing scripts (`sync_week_results.py`, `refresh_in_season.py`) already say they're meant to run via a **native Windows Scheduled Task** on Keith's own machine — completely outside any Claude session or the device-bridge mount, so neither the network-egress allowlist nor the mount's locking behavior ever come into play. Keith has now registered that Scheduled Task, so ESPN syncs run unattended and natively going forward. The Capabilities/network fix above turned out to matter for GroupMe (which only ever needs to fire from a live session, since posting the recap link is a one-off action after rendering) but not for ESPN's recurring sync, which shouldn't route through a Claude session at all.

**Practical effect:** don't reach for `device_bash` to run `sync_box_scores`/`sync_weekly_matchups`/etc. against the real, in-use database going forward — that's what caused the stuck journal here. Those belong on the native Scheduled Task. `device_bash` is still fine for read-only queries and for driving `scripts.render_weekly_recap`/`scripts.prepare_weekly_recap` (the recap-building half of the workflow, which reads already-synced data rather than writing large new batches).

---

## 2026-09-15 — GroupMe recap distribution unblocked via Capabilities

**Context:** Wanted to close the loop on `render_weekly_recap.py --post-groupme` (already built — posts a message via a GroupMe Bot, see `ffassistant/connectors/groupme.py`) by actually firing it. It failed from both this cloud session and the linked device's shell with the same error: a 403 at the network proxy layer for `api.groupme.com`, not a GroupMe API error — i.e. blocked before the request ever left the sandbox. This is the same shape of restriction already known for ESPN (see `smart_current_week`/sync notes — ESPN syncs have to run on Keith's own native machine, outside any Claude sandbox, for the same reason).

**Resolved:** Keith enabled broader network access in the Claude desktop app's Admin settings → Capabilities, then restarted the app — the restart was necessary for the new policy to actually take effect (the first retry immediately after the Capabilities change still failed; a clean quit-and-reopen fixed it). After that, `post_message()` succeeded from the device's shell on the first try.

**Practical effect:** `--post-groupme` can now run directly from a live session (this one or a future one) via the device link, no manual copy-paste needed for GroupMe distribution — the workflow described in `scripts/render_weekly_recap.py`'s docstring is now fully live for the GroupMe half. ESPN wasn't retested against the same Capabilities change (different host, not attempted) — treat that restriction as still in force until it's specifically verified otherwise.

---

## 2026-09-15 — Matchup Stories tab-highlight bug, plus recap-wide styling pass

**Bug:** Keith reported that the Matchup Stories tab buttons highlighted wrong — the first tab (Helmuth vs. Patel) was orange on load, but clicking any other tab cleared all highlighting, and clicking the *last* tab (Cissy vs. Walters) lit up the *first* tab instead.

**Root cause:** `_render_matchups` builds the tab markup as three flat runs — all `<input>`s, then all `<label>`s, then all panels — so a label is essentially never the *immediately following* sibling of its own input in the DOM (only the last input's next element happens to be the first label). The highlight rule was `.matchup-tab-input:checked + .matchup-tab-label`, which uses the adjacent-sibling combinator (`+`) — it only ever matched that one wraparound case, which is exactly the observed bug. The panel-switching rule right next to it (`:checked ~ #matchup-panel-N`) already used the general-sibling combinator (`~`) scoped by each tab's own id, which is why *that* part worked correctly the whole time.

**Fix:** generate one `:checked ~ label[for="matchup-tab-N"]` rule per tab (same `~` + per-id pattern as the panel rule, right next to it in `toggle_css`) instead of a single class-based `+` rule. This is DOM-order-proof and matches regardless of how many tabs wrap onto a second row at a given screen width.

**Styling pass, same conversation:** Keith asked for the orange accent color to be used more broadly and for more breathing room around subheaders in a few sections.
- `.recap-section h2` (all section headers, e.g. "🏟️ Matchup Stories") and `.matchup-headline` (the per-matchup Yahoo-style headline) now use `var(--accent)` instead of `var(--ink-strong)`/`var(--ink)` — `.side-subhead` ("🌟 Top Players" / "😲 Surprises") already used accent, so this makes all header levels consistent.
- `.owner-tag` (the owner nickname in parentheses next to a real team name, e.g. "Bijan'd meAt (KB)") now uses `var(--accent)` instead of `var(--ink-muted)`.
- More vertical space after subheaders: `.recap-section h2` margin-bottom 12px→16px, `.section-note` gained a 14px bottom margin (was 0 — this is what mainly closed the gap in Matchup Stories/Lineup Efficiency/Week # Preview, since all three go straight from the note into a table/tabs/grid), `.matchup-side ul` top margin 4px→8px, and `.matchup-narrative`/`.matchup-headline` top margins bumped slightly.

---

## 2026-09-15 — Matchup Stories styled on real Yahoo AI recaps

**Context:** Keith wanted the weekly recap's Matchup Stories to read more like Yahoo's own AI-generated matchup recaps rather than the plainer prose it started as. He supplied three real Yahoo recap URLs (private-league pages, fetched via WebFetch) as reference examples.

**Pattern extracted from the three Yahoo examples:** a punchy, punny headline built from team/player names ("American Njigba Warrior Makes The Vinegar Strokes Look Like a D- Student!"); a letter grade per team (school-report-card style, A+ down to D-); sarcastic similes and needling commentary aimed at the losing side ("about as useful as a screen door on a submarine," "like a chocolate teapot"); real over/under-projection numbers cited as the basis for the jokes, not invented flavor; and a closing forward-looking tease or rhetorical question about next week.

**Keith adopted the headline and the full snark level, but explicitly declined letter grades and the closing tease** — asked directly via each element rather than assumed. So TAMS' version: headline + body, both written in Yahoo-caliber trash-talk tone, but the body ends once this week's story is told (no A+/D- grade, no "can they rise from the ashes?" close).

**Narrative data model changed from a plain string to `{"headline": str, "body": str}` per matchup** (`ffassistant.recap.apply_narratives`/`narrative_brief`) — a structured pair rather than parsing a headline out of free text, since the two need separate HTML treatment (`.matchup-headline` vs `.matchup-narrative` in `recap_html.py`). `apply_narratives` still accepts a plain string too (treated as body-only, no headline) so an older narratives file written before this change doesn't break.

---

## 2026-09-07 — Canonical NFL team codes

**Context:** The Exposure page showed a rostered Commanders player (Jacory Croskey-Merritt) under a "WAS" team bucket *and* listed "WSH" as a team with zero exposure — two entries for one real NFL team. Root cause: no team-abbreviation normalization anywhere. Each source stores its own spelling — ESPN `WSH`, Yahoo title-case (`Was`, `Bal`, `Sea`), Sleeper and the rankings provider `WAS` (and `LA` for the Rams) — while the per-team reference tables (`nfl_team_byes`, `nfl_team_playoff_sos`, `nfl_team_schedule`, `nfl_team_implied_totals`) each key off a single spelling. `players.nfl_team` had accumulated `WAS`×9, `WSH`×2, `Was`×1, `LA`×2, title-case drift on eight more teams, and two literal `'None'` strings. Bye/SOS/implied-total joins were silently failing for every drifted row, not just on Exposure.

**New `ffassistant/nfl_teams.py` with `canonical_team_code()`** — the single normalizer: upper-case, strip, map known alternates onto the reference-table spelling (`WAS→WSH`, `LA/STL→LAR`, `SD→LAC`, `OAK→LV`, `JAC→JAX`, `ARZ→ARI`), and return `None` for non-team values (`""`, `FA`, `None`). Unknown codes pass through upper-cased rather than being dropped, so a future relocation/expansion team still lands somewhere until the map catches up. This generalizes the `LA`/`WAS`-only fix that already lived, DST-only, in `scripts/dedupe_dst_players.py` (now refactored to import it).

**Canonical spelling is whatever the reference-data CSVs already use** (`WSH`, `LAR`, `LV`, `JAX`) rather than the more common fantasy convention (`WAS`), because those tables and the DST dedupe script had already committed to it — changing the smaller, static side would have been churn for churn's sake. The one drifted CSV cell (`implied_totals_2026.csv` had `WAS`) was corrected, and all four `scripts/import_*.py` reference-data importers now run team codes (including opponent columns) through `canonical_team_code()` as cheap insurance against future CSV drift.

**Normalization applied at the ingest layer, not the connectors.** All four `players.nfl_team` write sites — `ingest/espn.py`, `ingest/yahoo.py`, `ingest/sleeper.py`, `ingest/rankings.py` — now canonicalize on write. The ingest layer was chosen over the connectors because it's the single DB-write boundary and it's where the resync-update below lives; connectors keep returning raw-ish platform values.

**`nfl_team` is now also refreshed on resync, not just at player creation** (`refresh_nfl_team()` in `ingest/_teams.py`) — for the three platform ingests only, since structured platform roster data is authoritative for who's on a team (the same reasoning behind their auto-create-on-miss behavior). Rankings ingest still only sets `nfl_team` when it *creates* a player, consistent with treating scraped rankings names as lower-trust. A `None` (free agent / missing) never blanks a known team. Previously a traded/signed player kept his old team indefinitely.

**One-time backfill:** `scripts/normalize_player_teams.py` (idempotent, same pattern as `tag_rookies.py` / `dedupe_dst_players.py`) rewrites existing `players.nfl_team` through the normalizer. Run against the live DB: 20 players re-coded, 4 `'None'`/junk values cleared; a follow-up `dedupe_dst_players` run merged 10 DST rows that had drifted in since it was last run.

---

## 2026-08-13 — Good/Bad Offense tag from average implied team totals

**Context:** Keith wanted a way to tag offenses as good or bad for the draft, based on average implied team total (a proxy for how many points a team's offense is expected to score, derived from game-line odds) across the season.

**New `nfl_team_implied_totals` table holds each team's average implied total for weeks 1-17, the best-ball regular season (1-14), and the fantasy playoffs (15-17)** — same shape and per-season CSV-import pattern as the existing `nfl_team_playoff_sos` table (`data/implied_totals_2026.csv` + `scripts/import_implied_totals.py`, mirroring `import_playoff_sos.py`). `offense_rank` (1 = highest-scoring offense of the 32) is precomputed directly in the source CSV rather than derived at read time, same convention already used for `nfl_team_playoff_sos.sos_rank`.

**Rank list gets a new Good/Bad Offense tag, reusing the existing Hard/Easy SOS top/bottom-8-of-32 convention (`OFFENSE_NOTABLE_RANK = 8` in `draft.js`)** rather than inventing a new threshold — top 8 offenses by implied total get "Good Offense" (positive), bottom 8 get "Bad Offense" (caution), joined onto the rankings API response by `nfl_team` the same way `sos_rank` already is.

**Source stays unnamed, same as the playoff-SOS odds data** — per the confidentiality rule (see CLAUDE.md), the specific site the numbers came from isn't referenced anywhere committed to the repo, only "game-line odds" generically.

---

## 2026-08-09 — Schedule tab in the Draft tool

**Context:** Keith wanted a full-season schedule grid added to the draft tool — teams down the side, weeks 1-17 across the top, opponent shown with the usual `@` prefix for away games, and the cell background tinted to flag easy vs. tough matchups at a glance during a draft.

**New `nfl_team_schedule` table holds weeks 1-17 opponent/home-away only — bye weeks stay in the existing `nfl_team_byes` table rather than being duplicated into both.** The Schedule tab's API endpoint joins the two at read time. Loaded the same way as the existing `nfl_team_byes`/`nfl_team_playoff_sos` reference tables: a static per-season CSV (`data/nfl_schedule_2026.csv`) sourced from the public schedule release, imported by a new one-time script (`scripts/import_schedule.py`). Before trusting the fetched data, cross-checked its derived bye week for all 32 teams against the already-in-use `bye_weeks_2026.csv` — all 32 matched, which was enough confidence to proceed without a second independent source.

**Matchup difficulty (green/red cell backgrounds) reuses the existing "Hard/Easy SOS" convention instead of inventing a new threshold** — rank all 32 teams by season win total (`nfl_team_playoff_sos.own_implied_wins`, already in the DB) and flag the top 8 (toughest opponents) red, bottom 8 (easiest) green, leaving the middle 16 neutral. This is the same `SOS_NOTABLE_RANK = 8` cutoff `draft.js` already uses for the Hard/Easy SOS tags on the main Draft tab, just applied per-week across the full season instead of only to weeks 15-17. The rank is computed at request time in the API rather than stored, since it only depends on the season-wide win-total list, not which week's matchup is being looked at.

**Schedule tab sits in the Draft tool's tab bar (Draft | Grid | Combined | Tiers | Rosters | Schedule) even though its data isn't league-scoped**, same tradeoff already accepted for Exposure being cross-league — not worth restructuring the app's per-section league-gating for one tab when a league is effectively always selected anyway once inside the Draft tool.

---

## 2026-07-30/31 — Tier display and matching fixes, W-L All Years finishes grid

**Context:** A batch of small fixes and additions that came out of using the draft tool and W-L tracker against real data — a tier page with an unusual separator, a curly-vs-straight apostrophe mismatch, ambiguous tier numbers in the mixed-position rank list, and two W-L All Years follow-ups.

**Apostrophe normalization added to player-name matching.** Tier pages render player names with a curly apostrophe while the draft-rankings feed uses a straight one, so names like Ja'Marr Chase and De'Von Achane were falling through to `unresolved_aliases` on tier lookups despite being an obvious match. Both apostrophe styles are now stripped/normalized before comparison in `name_matching.py`, alongside the existing suffix-normalization step rather than as a separate matching pass.

**Tier-page parser now handles comma-separated player lists, not just the usual `>` separator.** One deep TE tier used commas between names instead of the `>` delimiter the rest of the source uses, which was collapsing the whole tier into a single bogus concatenated "name" instead of splitting it into individual players. The parser in `connectors/rankings.py` now splits on either separator.

**Tier numbers in the Draft tab's rank list are now prefixed with position (RB1, WR1, ...) instead of shown bare.** Tier numbering resets per position, so a bare "1" in a list that mixes positions together was ambiguous between, say, an RB1 and a WR1. Applied in both `draft.js` and `tiers.js` so the two views stay consistent.

**W-L All Years 1st/2nd/3rd counts now show the specific finish years on hover**, not just a bare count. `/api/wl/all_time` returns the years per finish position, surfaced as a hover tooltip — small addition, but the count alone didn't say *when*, which matters for a 13-year history.

**Added a league x year finishes grid to the W-L All Years tab**, via a new `/api/wl/finishes` endpoint returning every league's finish position for every year in the data range through the current year. Rendered as a table below the existing rollup, with gold/silver/bronze backgrounds for 1st/2nd/3rd, plain for 4th+, and a diagonal hatch for years a league has no recorded season — the same conditional-formatting instinct carried over from the legacy spreadsheet elsewhere in this project, applied here to give an at-a-glance view of finish history per league that the rollup's aggregate counts alone didn't show.

---

## 2026-07-26 — Backfield role tags (Bellcow / Committee / One-injury-away)

**Context:** Keith wanted three more rank-list tags for RB backfield
situations — Bellcow (green), Committee (red), One-injury-away (green) —
with a hand-curated player list per tag pasted directly in chat.

**New `player_role_tags` table, separate from `player_manual_tags`, not an
extra value on it.** Confirmed with Keith rather than assumed: a role call
(e.g. "Committee") and the existing target/avoid call (e.g. "Shy-away") are
independent axes and a player can carry both at once, so combining them into
one single-value-per-player column would have forced a choice that doesn't
reflect how Keith actually thinks about these players. The rank list's Team
cell got a second click-to-cycle target for it (none → Bellcow → Committee →
One-injury-away → none), parallel to the existing Player Name cell's
Sleeper/Shy-away cycle.

**Player list stored in a gitignored `data/player_roles_2026.json`, imported
by a small committed script (`scripts/tag_player_roles.py`), not hardcoded.**
Same reasoning as the manual sleeper/shy-away notes (2026-07-18 entry): this
is Keith's own evolving read on each backfield, not stable code, and the
existing `data/*.json` gitignore rule already covered the right spot for it.

**Matching scoped to position 'RB'** (all three roles are RB-only fantasy
concepts) and routed through the normal `name_matching.match_player`
pipeline, unlike the rookie-tag script's standalone matcher — this list is
~50 hand-picked real players, not thousands of irrelevant entries, so the
`unresolved_aliases` review queue is exactly the right place for anything
that doesn't resolve. One entry (James Conner) queued unresolved on the real
run — he isn't in this project's `players` table yet (outside the current
rankings pool), not a matching bug.

---

## 2026-07-26 — Rookie tag

**Context:** Keith wanted a visual "Rookie" tag on the draft rank list, colored
distinctly from the existing green (positive) and red (caution) tag chips.

**Added `players.is_rookie` as a real column, not a `player_manual_tags`
entry.** Rookie status is an objective fact about a player, unlike the
existing `sleeper`/`shy_away` tags in `player_manual_tags`, which are Keith's
own subjective target/avoid calls (see the 2026-07-18 manual-calls entry).
Mixing the two would have blurred that table's meaning.

**Sourced from Sleeper's public player data (`years_exp == 0`), not the
rankings provider.** Sleeper already ships a free, no-auth read endpoint with
this exact field, and this project already has a connector for it — no need
to add rookie-detection logic to the (deliberately unnamed, per CLAUDE.md)
rankings-provider ingestion.

**Matched by name+position directly against this project's own `players`
table, not through the general `name_matching.match_player` pipeline.** That
pipeline queues every unresolved name into `unresolved_aliases` for manual
review — right for a real roster/rankings source, but Sleeper's player list
includes thousands of practice-squad/inactive names this project has no use
for; routing all of them through the review queue would have swamped it.
Built a small standalone matcher in `scripts/tag_rookies.py` instead: index
Sleeper's data by (normalized name, position), then look up each of this
project's own (much smaller, ~300-player) rows against it. Ambiguous
collisions in Sleeper's data (same normalized name/position, conflicting
rookie status) are left unmatched rather than guessed at, same philosophy as
the exact/suffix-normalized pipeline elsewhere.

**Known gap: nicknames aren't bridged.** A handful of well-known veterans
(e.g. a player whose canonical row uses a common nickname Sleeper doesn't)
came back unmatched on the real data — harmless here since none of them were
actual rookies, but the same category of limitation as the rest of the
project's deterministic name matching, which doesn't attempt nickname
resolution. Left unresolved (printed for manual review) rather than adding
guessing logic.

**Existing local `data/ffassistant.db` needed a real migration, not just a
schema.sql edit.** `CREATE TABLE IF NOT EXISTS` only covers brand-new
databases; added a small `_migrate()` step to `ffassistant/db.py`'s
`init_db()` that runs `ALTER TABLE ... ADD COLUMN` when the column is
missing, so the one shared db file picks up new columns without a full
reinit.

---

## 2026-07-18 — Team display-name override

**Context:** Keith thinks of teams by the actual owner ("Mike," "Steve"), not
whatever name they've set on the platform, and platform team names get
overwritten on every re-sync anyway — there was no durable place to attach a
personal label that would survive a re-sync.

**Added a nullable `teams.display_name` column, left untouched by every
platform sync** (`team_name` remains sync-owned, overwritten as before).
`NULL` means "just use `team_name`."

**Coalesced at the SQL layer, not in each frontend view.** Every endpoint
that already returns a `team_name` field for display (`get_teams`,
`list_leagues`'s `my_team_name`, draft-picks' on-the-clock/pick-history)
now returns `COALESCE(display_name, team_name)` under that same field name.
This meant the Draft tab, Grid tab, and Rosters tab — all of which already
just render whatever `team_name` they're handed — picked up the override
for free, with zero changes to any of those three files. Only League
Settings' team table needed real UI work, since it's the one place that
needs *both* values at once: the raw pulled name (so Keith can still see what
the platform actually calls the team) alongside an editable override input.
`get_teams` exposes the raw value too, under `platform_team_name`, just for
that table.

**Blank input resets to the pulled name, rather than requiring an exact
retype.** Submitting an empty/whitespace-only display name clears the
column back to `NULL` server-side, so the override just falls away and
`team_name` takes over again on next render — Keith doesn't need to
remember or retype whatever the platform originally called the team.

---

## 2026-07-18 — Manual player-call notes import

**Context:** Keith keeps a gitignored markdown file of sleeper/shy-away player
calls transcribed by hand from outside draft-prep research, grouped by team,
each line carrying a player name, a SLEEPER or SHY-AWAY verdict, an approximate
timestamp, and a one-sentence reason. Per CLAUDE.md's confidentiality rule,
neither that file nor its source is named anywhere in this repo — it's referred
to generically as "manual player-call notes."

**Built a one-off import script (`scripts/import_manual_calls.py`), not a
recurring ingestion pipeline.** Unlike the rankings sync, these notes are a
single hand-curated snapshot from a point-in-time source, not something that
refreshes on a schedule — a run-once script matches how the data actually
arrives, following the same shape as `seed_players_from_rankings.py` and the
other one-off `scripts/import_*.py` files.

**Verdict parsing only skips lines explicitly marked ambiguous ("mixed",
"split opinion", or carrying both/neither signal-word).** Everything else —
including "mild SLEEPER," parenthetical qualifiers like "(buy-low)," or a
name written as two players separated by a slash — is treated as a real,
single-verdict line and passed to the matching pipeline. Names that don't
resolve cleanly (slash-separated alternates, a position description standing
in for a real name, etc.) fall through to `unresolved_aliases` for manual
review exactly like any other source, rather than adding source-specific
guessing logic to the parser.

**Reused the existing exact -> suffix-normalized -> manual-override matching
pipeline with a generic source tag,** consistent with how the rankings
provider is handled — no separate matching logic for this source, no source
name in the tag string.

**Open question, not resolved here: should `player_manual_tags` grow a
`note`/`source` column?** The table currently stores one tag per player with
no reasoning, source, or timestamp — fine when every tag was Keith's own gut
call, but this import is the first time tags are coming from an external
source, and the one-sentence reasoning behind each call is being discarded on
import. Left as-is for now since nothing downstream needs it yet; flagged for
Keith to decide rather than adding a schema column unasked.

---

## 2026-07-05 — Win/loss tracking build

**Context:** Building the W-L tracker (design locked in 2026-07-04) against the
real legacy spreadsheet surfaced a schema problem the design phase hadn't
caught, plus a few real-data quirks the import had to handle.

**Decision: decouple W-L history from the live `leagues`/`teams` tables.**
Keith plans to re-import live leagues fresh each season (Yahoo's platform
league IDs change year over year) and doesn't want stale leagues cluttering
Draft/In-season's selector. The original schema had `matchups`/`league_seasons`
cascading off `leagues.league_id` — deleting a stale live league to keep that
selector clean would have destroyed years of W-L history with it. Fixed by
adding a `league_history` table: a stable identity for a real-world league
across seasons, created once and never touched by the live-league churn.
`league_seasons`/`matchups` now key off `league_history_id` instead. Draft/
In-season/Exposure are unaffected — they keep reading the live `leagues`/
`teams` tables exactly as before; only W-L reads from `league_history`. Same
idea as the player-identity/alias split, applied to leagues.

**`matchups.team_id`/`opponent_team_id` dropped, not retargeted.** The legacy
data never tracked opponent identity, and there's only ever one row per
league-history per week (always "my" result) — `team_id` was redundant once
`league_history_id` existed. Both tables were still empty in the real DB at
the time, so this was a clean redefinition, not a migration.

**Real-data quirks the import had to handle, found by running it against the
actual file rather than guessing at the shape:**
- A handful of rows have real scores but a blank Outcome cell (manual-entry
  gaps in the original sheet) — outcome is now derived from points_for vs.
  points_against rather than trusting a blank cell.
- Rows with no scores at all (`differential = 0`, everything else blank) are
  weeks that simply hadn't been played/entered yet as of the sheet's last
  save — skipped entirely rather than imported as fake 0-0 ties.
- The "Guillotine" league (a survivor/elimination format) records a weekly
  rank in the Outcome column instead of a real W/L, with points_for always
  equal to points_against (no true opponent). Its head-to-head schema doesn't
  apply to that format at all, so those rows are skipped — Guillotine still
  gets its season-level record (which is genuinely 0-0-0, since no head-to-
  head result was ever recorded for it), just no weekly matchup rows.
- Added a nullable `playoff_round` column (`semifinal`/`final`/`third_place`)
  to `matchups` — the sheet had this as a free per-week marker CLAUDE.md's
  original spec didn't call for, but it cost nothing to keep.

**Skipped:** the "All Years" sheet had a second, un-specified sub-table
(per-year score-vs-league-average, semifinal W/L counts) — Keith was using it
informally to check a semifinal-losses pattern, not part of the planned views.
Left out of this build.

**Manual entry included, not deferred.** CLAUDE.md frames weekly results as
"filled in by hand today" — the existing baseline workflow, not the "future
automation" (read-only connector sync, still not committed to). The Games
view's click-to-edit week rows are that same manual workflow moved into the
tool, so 2026 and beyond have somewhere to go.

---

## 2026-07-04 — Win/loss tracking design

**Context:** Keith laid out what he wants from the W-L tracker, based on the shape of the legacy W-L 2025.xlsx (13 years of history, per-year and all-years rollups).

**Decisions:**

- **Four year-scoped views, selected by a year picker (not a league picker — these span all leagues at once):**
  1. Game-by-game results per league for the selected year (league, week, PF, PA, differential) — matches the legacy "20XX Results" sheet.
  2. Weekly aggregate across all leagues combined: net games-above-even for that week, plus a running cumulative total through the season.
  3. League summary for the year: one row per league with W/L/T, buy-in, max possible payout, actual payout, and finishing position — matches the legacy per-year sheet's columns.
  4. Close games: wins and losses with a margin under 6 points, showing league, week, and margin. Fixed threshold (6 points), not a relative/percentage rule or an unthresholded sorted list — Keith had a specific number already in mind from how he'd used the legacy sheet.
- **One all-years rollup, per league:** W/L/T, win percentage, years played, 1st/2nd/3rd-place finish counts, points for, points against. Points for/against were columns the legacy "All Years" sheet had but never actually filled in — this is a real gap the new tool closes, not just a carryover.
- **W-L becomes a fifth peer in the app-level nav**, alongside Draft, In-season, Exposure, and League settings.

**Games view correction:** initially built as one combined table (Week, League, Outcome, PF, PA, Diff all in one flat list). Keith corrected this — the legacy per-year sheet actually gives each league its own block, with weeks 1-17 as rows and a total row at the bottom, arranged side by side across the sheet. Rebuilt as one card per league, horizontally scrollable — the same pattern already used for the draft tool's Grid (team columns) and Rosters (team cards) tabs. Each week row shows PF and PA scores alongside outcome and differential, not just the differential.

**Future automation note:** weekly game results (PF/PA/outcome) have always been filled in by hand. That doesn't have to stay true going forward — the platform connectors are already planned as read-only and already need matchup data as part of the shared data model, so current/future-season results could populate automatically the same way rosters and settings do. Historical years (2013 through last season) stay a one-time import from the legacy spreadsheet, since platforms don't expose that retroactively. Manual entry remains available as a fallback for anything the APIs don't cover cleanly. Not a commitment yet, just a noted direction.

---

## 2026-07-04 — App-level navigation shape

**Context:** With Draft, In-season, and Exposure each designed as their own sections, Keith asked where league configuration (names, platforms, scoring, roster construction) fits.

**Decision:** League settings get their own shared section too — formalizing the legacy "Settings" sheet's role as a single table that every other part of the app reads from, rather than each module keeping its own copy. It's a distinct section from the three functional views, but a low-frequency one (setup/edit leagues) rather than something checked regularly.

**Resulting app-level nav:** Draft | In-season | Exposure | League settings (W-L tracking still to be designed and placed).

---

## 2026-07-04 — In-season tool design

**Context:** Keith walked through his actual weekly routine: Tuesday night waiver prep (before the rankings provider's weekly refresh, so more subjective), Wednesday night once the rankings provider's rest-of-season and weekly rankings are both out (waiver targets + setting lineups), then Thursday/Sunday-morning/Monday re-checks before each slate locks. He also pointed to the legacy "Weekly Rank Eval" tab (Manager 2025.xlsm) as the reference for two of the views.

**Decisions:**

- **Two core views, mirroring the legacy sheet exactly:** Weekly (Rostered | Available) and Rest-of-season (Rostered | Available), both grouped by position, scoped to one league at a time via the shared league-selector pattern.
- **Thursday/Sunday/Monday re-checks reuse the Wednesday lineup view as-is** — same screen, just reopened with whatever's refreshed since, rather than a separate "what changed" diff view.
- **Swap-candidate judgment calls shown as plain numbers, not a computed threshold** — same approach as the draft tool's ADP lookahead: your starter's rank sits next to the closest bench alternatives at that position, and Keith makes the call rather than the tool deciding what counts as "close enough."
- **Tuesday's pre-refresh step gets lightweight support, built around the rankings provider's separate "Waiver Wire" suggestion content** (distinct from its numeric rankings tables — a written list of recommended pickups). The tool cross-references those suggested names against what's actually available (unrostered) in each of Keith's leagues, shown alongside his own worst-ranked players per position using the last available data (since that week's rankings refresh hasn't happened yet). This means the rankings-ingestion layer needs to handle more than tables — it also needs to parse an editorial suggestion list as its own content type.
- **Automation stays hybrid, as already decided for the core architecture** — scheduled pulls for the routine Tuesday/Wednesday/Thursday/Sunday/Monday refreshes, with manual/on-demand refresh always available too.

**Follow-up: "worst players" and "available" list behavior**

- **Raw rank is sufficient for sorting "worst rostered players"** — no extra tie-breaking logic needed.
- **Unranked players (injured/suspended for the week) still need to show up in the worst-players list**, not disappear just because that week's rankings omit them. They should be flagged with their status (injured/suspended/bye) rather than silently dropped — this means the in-season data model needs a player-status field per roster spot, most likely sourced from the platforms' own roster data (which typically carries injury designations) rather than from the rankings provider. Not yet verified which platforms expose this cleanly — flagged to check during connector build.
- **The "Available" list is never gated by whether it beats your roster.** It always shows the best-ranked available options at a position, even in weeks where none of them would actually improve on your worst rostered player — useful for depth/bye-week visibility, not just upgrade-hunting.
- **A visual indicator connects the two lists**: highlight when an available player's rank is better than one of your lowest-ranked rostered players at that position (an unranked/injured rostered player counts as automatically beaten). Surfaces real opportunities without hiding the baseline "who's out there" view.

**Scope boundary: advisory only, no write-back to platforms.** The tool surfaces suggestions (waiver targets, lineup swaps) but Keith executes the actual add/drop or lineup change directly in ESPN/Yahoo/Sleeper himself. This means platform connectors only need read access (rosters, league settings, waiver priority, matchups) — no transactional/write API calls, which simplifies auth scope and removes any risk of the tool making a roster move on its own.

**No separate lineup-setting screen needed.** The Weekly Ranks view (rostered players' weekly rank per position, with side-by-side comparisons against close alternatives) doubles as the lineup-setting tool — there's no additional "apply this lineup" interaction to design, since Keith sets the actual lineup in the platform itself. This closes out the in-season view design: Weekly and ROS Rostered-vs-Available cover waiver prep, waiver targeting, and lineup decisions all in one pair of views.

**Weekly view needs DST and K; rest-of-season doesn't.** Keith streams both positions frequently (matchup-based weekly swaps), so they need the same Rostered-vs-Available treatment as QB/RB/WR/TE in the Weekly tab. ROS doesn't need this — DST/K aren't rest-of-season strategic assets the way skill positions are, so that view stays QB/RB/WR/TE only.

---

## 2026-07-04 — Draft tool screen layout

**Context:** Keith laid out the full set of information the draft experience needs to show — per-league rankings with tiers/colors/round-value tracking, position-run pace, the full team x round board, per-team position-filled status, an ADP lookahead for value/wait tradeoffs, projected starter strength by team, bye-week clustering, cross-league exposure, and a playoff strength-of-schedule tag. He asked for a layout recommendation based on screen real estate (has to work on a laptop) and how these pieces cross over with each other, rather than specifying the screen breakdown himself.

**Decisions:**

- **Draft and Room merge into one screen, not two tabs.** The rankings list (with tiers, colors, round-value chips, playoff-SOS tag) is the main content; a right-hand rail holds your roster/position needs, the team-by-position matrix with the safe-to-wait signal, and the ADP lookahead — all visible without switching tabs, since these are exactly the things you weigh together while deciding a live pick under time pressure. Rail sections are collapsible so the laptop-width layout doesn't feel cramped when you don't need every panel open.
- **Grid (full team x round board) stays a separate tab.** Different layout shape entirely (wide matrix vs. a list), and it's used for audit/correction during and after the draft rather than for the moment-to-moment pick decision — low crossover with the live view.
- **Rosters (projected starters, relative strength by position, bye-week clustering) stays a separate tab.** Reflection/comparison view, not something you need mid-pick.
- **Exposure is promoted out of the draft tool entirely.** Since it matters just as much in-season after trades and waivers as it does during drafts, it becomes a shared, year-round view at the app level (alongside Draft and In-season), not nested under either one.

**Resulting structure:** app-level nav = Draft | In-season | Exposure (W-L tracking to be placed once discussed). Within Draft for a given league: Draft (board + rail) | Grid | Rosters.

**Follow-up refinements:**

- **Rank list column order:** Rank, then Player name, then Position — matching the legacy sheet's column order. (Earlier mockup had put the position badge before the player name within the cell; corrected.)
- **Grid tab carries forward the legacy position-count summary.** Each per-league "Draft Board" sheet had a block directly under the round-by-round grid — one row per position (QB/RB/WR/TE/DST/K), one column per team — showing a live count of how many players that team has drafted at each position, with conditional formatting that highlights a team's cell once that count clears the starter requirement for that position (from league settings). Carrying this forward as-is in the new Grid tab, rather than only surfacing it in the Draft tab's "Team needs" rail panel.
- **ADP lookahead is a longer, plainer list than first mocked up.** The legacy "ADP Next" sheet listed roughly the next 10-20 players sorted by ADP ascending, with Rank/Player/Position/Team/Bye/ADP/Pos Tier columns side by side — letting Keith compare his own rank against market ADP directly and spot the gap himself. Replacing the earlier probability-bar mockup with this simpler, longer, sortable list to match.
- **Position colors carried over from the source workbook.** QB = green, RB = blue, WR = red, matching the legacy "Draft Station" sheet's header gradient fills. TE, DST, and K (uncolored in the source) get pink, amber, and purple respectively — distinct from each other and from QB/RB/WR, per feedback that the first pass (teal/gray/gray) wasn't distinct enough.
- **Grid tab gets per-cell click-to-edit** for correcting a specific pick after the fact, and scales to the full team count (up to 18) via horizontal scroll rather than trying to compress everything to one screen width.
- **Rosters tab redesigned around the legacy "Live Rosters" sheet.** That sheet organizes by position (QB/RB/WR/TE sections), with one column per team showing that team's relative rank at the position (compared to the rest of the league) plus the actual rostered players — starters first, bench below. Rebuilding the Rosters tab this way instead of the earlier single 0-100 "strength score" table, since Keith wants to see the actual players, not just an abstracted number.
- **Rosters tab regrouped by team, not by position.** Keith clarified the legacy sheet is really structured as one box per team (up to 18), each box containing all of that team's positions stacked inside it — not position-sectioned tables with teams as columns. Rebuilt as one card per team (QB/RB/WR/TE with rank + starters/bench inside each card), arranged in a horizontally scrollable row so it scales to the full team count the same way the Grid tab does. Bench players are shown dimmed rather than under a "Bench" text label, per feedback.
- **League selector is one shared control above the Draft/Grid/Rosters tab bar**, not duplicated per tab — switching tabs keeps the same league in view rather than resetting it. In-season will get its own equivalent selector later; Exposure doesn't need one since it's cross-league by design.
- **Bye-week info moves to the Draft tab**, attached to Keith's own roster panel in the rail, rather than living on the Rosters tab.

---

## 2026-07-04 — Draft-day pick entry

**Context:** Working through the draft board UI, specifically how picks get recorded during a live draft so the tool always knows who's taken and by whom, across leagues where drafting happens differently (some live inside the platform's own draft room, some over a call or in person and entered afterward).

**Decisions:**

- **Order-driven entry, not per-pick team selection.** Snake draft order is fixed and known from each league's settings, so the tool tracks "on the clock" automatically and only needs the player name per pick — search, hit enter, done. Team attribution and clock advancement happen automatically from the known order, with an "undo/edit pick" control for corrections (typos, out-of-order hearsay, autopicks). This is the reliable baseline for every league regardless of how the draft happens.
- **Live auto-poll from the platform is a possible later enhancement, not a commitment.** Since some leagues draft live in-platform and others don't, manual entry has to work everywhere anyway. Whether ESPN/Yahoo/Sleeper expose usable in-progress draft data (versus only post-completion) hasn't been verified — worth investigating later for the in-platform leagues, but not something to design around yet.
- **Every team's roster-in-progress is tracked during the draft, not just Keith's** — this is why order-driven attribution matters and isn't just a bookkeeping shortcut. Knowing which positions every other team has already filled enables a "safe to wait" read: if the teams picking before Keith's next turn already have a given position's starting slots filled, there's low risk of a run on it and he can punt that position for now. This mirrors what the legacy system's per-league "Heat Map" and "Team Exposure" sheets were already tracking, so it's a validated need carried forward, not new scope.

---

## 2026-07-04 — Core architecture

**Context:** Full scope is now defined: managing 10 leagues across three platforms (ESPN, Yahoo, Sleeper), each with different sizes and scoring systems. A prior Excel/VBA + Python system (not committed to this repo) handled this manually for years and informed a lot of this design. Three functions are required: draft/post-draft analysis, in-season management (rankings + roster/waiver data → start/sit and waiver suggestions), and long-term win/loss and payout tracking.

**Decisions:**

- **Single local database as the source of truth.** SQLite replaces the old spreadsheet-per-concern approach. One file holds league settings/scoring, canonical players + per-platform name aliases, rankings (draft, weekly, rest-of-season), rosters/transactions/waiver priority, and matchup history. A single-file database was also the deciding factor for the access-model decision below — it's trivial to copy or sync, unlike a server-based database.
- **Deterministic player-name matching, not LLM-based.** Platform and rankings-provider name variants (e.g. suffix differences like "Kenneth Walker" vs "Kenneth Walker III") get resolved with a rules-based pipeline — exact match, then normalized/suffix-stripped match, then a manual override table for anything left over — rather than asking a model to reconcile names on every run. Keeps the system fast and avoids unnecessary token spend, which was an explicit goal from the start.
- **Rankings source stays generic in code.** The site we pull rankings from is intentionally not named anywhere in this public repo — code and docs refer to it as a generic "rankings provider," with real source URLs and any provider-specific handling kept in a local, untracked config file. This is a personal preference around not tipping off league competitors, not a technical requirement.
- **Draft-day tool runs locally, synced by hand.** Rather than hosting the app somewhere reachable from any device, it runs as a local app on whichever machine is at the draft, with the database file synced over beforehand. Chosen for simplicity and zero hosting cost/security surface, at the cost of needing to remember the sync step before each draft.
- **Stack: Python backend, JS frontend.** Data pipelines, platform API connectors, and rankings ingestion stay in Python — it directly reuses lessons from the legacy `yahoo_fantasy_api`/`espn_api` scripts. The draft-day board and any dashboards get a lightweight JS frontend talking to a local Python API, since real-time filtering/searching across hundreds of players during a live draft needs snappier interactivity than server-rendered pages give.
- **Hybrid automation for in-season data pulls, desktop as home base.** Routine pulls (weekly rankings, rosters) run on a schedule on the desktop, which is on consistently enough that this isn't a real gap. The laptop is treated as an on-demand/draft-day companion rather than a second scheduled host — it works from whatever the database looked like at last sync, with a manual refresh available anytime.

**Security note carried over:** the legacy `espnsecrets.py` file has live ESPN session credentials hardcoded in plaintext. Not yet resolved — needs rotating and moving to a local, gitignored secrets file (or env vars) before any platform-connector code is written.

**Next up:** repo scaffolding and data model design, likely picked up in Claude Code given the git/GitHub constraints noted below.

---

## 2026-07-04 — Project kickoff and repo setup

**Context:** Starting the Fantasy Football Assistant project. Goal is to manage teams across multiple leagues and platforms, with the build documented for a job-seeking portfolio alongside a public GitHub repo (https://github.com/keithtruong/fantasy-football-assistant).

**Decisions:**

- **Documentation-first start.** Before any solutioning on scope or architecture, set up a README and a decision journal so every subsequent choice gets recorded as it happens rather than reconstructed later.
- **Decision log format:** a single `DECISIONS.md` file (not a per-entry folder), written in portfolio-readable style — plain-English context and rationale, not just terse commit-style notes — since this doubles as a work sample for recruiters.
- **Git setup:** local repo initialized with `origin` pointed at the existing GitHub repo; push deferred until credentials/auth are confirmed.

**Note on environment:** git operations against the connected project folder failed in this session — the folder is mounted through a network/FUSE layer that doesn't support git's file-locking behavior (`.git/config` came back corrupted). Repo history was built in a local sandbox path instead, with the plain files copied into the project folder. Running `git init` directly from a native terminal on the local machine (not through this mount) is expected to work normally — see the commands below.

**To connect this folder to GitHub, run from a terminal in this folder:**

```
git init
git add .
git commit -m "Initial commit: README and decision journal"
git branch -M main
git remote add origin https://github.com/keithtruong/fantasy-football-assistant.git
git push -u origin main
```

**Next up:** high-level discussion of project scope (leagues, platforms, core use cases) before any architecture or tooling decisions are made.

## 2026-10-19 — Watchdog refresh limit raised from 4 to 7 days

**Context:** The watchdog alerted "In-season refresh hasn't succeeded since 4 days ago" on Mon 10/19. Task Scheduler showed the task was healthy: it last ran Wed 10/14 at 9pm with result 0, had no missed runs, and was next due Tue 10/20 at 7:30pm. Its Tue/Wed-only schedule leaves a gap of almost 6 days, so the 4-day limit would have alerted every week.

**Fix:** `REFRESH_MAX_AGE` is now 7 days. Also added a Sunday 10:45am CT trigger, after inactives are announced and before the noon kickoffs, so lineups get fresh statuses and news. Keith added it in an elevated PowerShell window because the task runs S4U. Note that the in-app "Refresh All Leagues" button doesn't write the `in_season_refresh` heartbeat. Only the scheduled script does.

## 2026-11-14 — Weekly and ROS refresh buttons now refresh every scoring format

**Context:** "Refresh Weekly Rankings" only refreshed the scoring format of the league being viewed. Keith refreshed weekly rankings while viewing a PPR league, but his Superflex league reads a different format, so it kept stale rankings and he missed a big waiver/lineup opportunity. The ROS button had the same problem: it refreshed only one of its two formats (half-PPR or superflex).

**Fix:** Both buttons now send `all_formats: true`. The server syncs every format, the same set the scheduled full refresh uses (`WEEKLY_SCORING_FORMATS`/`ROS_SCORING_FORMATS` in `ffassistant/refresh.py`). One format failing doesn't stop the others. The response names any formats that failed, and the status line turns into a warning so a partial failure doesn't look like a clean refresh. The request returns 502 only if every format fails. The viewed league still decides which format's player count shows in the status line.

**Alternative considered:** Keeping the button per-league and adding a warning that other formats are stale. Rejected because one extra provider fetch per format costs very little next to a missed pickup, and the per-league scope was never something Keith wanted.

## 2026-12-02 — Scheduled refresh retries ROS rankings once before failing

**Context:** The watchdog flagged the in-season refresh as failed on two Tuesdays in a row (11/24 and 12/1), both on the 7:30pm CT run. The refresh log showed the same pattern both times: weekly rankings for the new week came back empty (not published yet, which was logged as zero rows, not an error), and the rest-of-season fetch failed: a 403 on 11/24 and "data marker not found… session cookie may be invalid" on 12/1. That ROS failure alone caused exit code 1. A manual run 44 minutes later on 12/1 got ROS fine, and Wednesday's 9pm run got everything, so this was timing (the run landed while the rankings provider was mid-update), not an expired cookie.

**Fix:** `run_full_refresh` takes an optional `ros_retry_delay_s`. If ROS fails, it waits that long and tries once more; the scheduled script passes 45 minutes. A retry that still fails is still an error, so a genuinely expired cookie still alerts. The in-app button leaves it unset so it never blocks on a sleep. A week whose weekly rankings come back completely empty now gets a plain "aren't posted yet — not an error" line in the refresh log instead of bare zeros.

**Alternative considered:** Moving the Tuesday 7:30pm trigger later. Not done from a Claude session because the task runs S4U and needs an elevated PowerShell window. It can still be combined with the retry. If the session-cookie message ever appears outside the Tuesday-evening window, or survives the retry, refresh the cookie.
