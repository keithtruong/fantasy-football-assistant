// Thin fetch wrapper for the local Flask API. No build step — plain ES module.

async function request(path, options) {
  const resp = await fetch(path, options);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body.description || `Request failed: ${resp.status}`);
  }
  if (resp.status === 204) return null;
  return resp.json();
}

const JSON_HEADERS = { "Content-Type": "application/json" };

export const api = {
  getLeagues: (includeInactive = false) =>
    request(`/api/leagues${includeInactive ? "?include_inactive=1" : ""}`),
  createLeague: (payload) =>
    request("/api/leagues", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify(payload) }),
  updateLeague: (leagueId, payload) =>
    request(`/api/leagues/${leagueId}`, { method: "PUT", headers: JSON_HEADERS, body: JSON.stringify(payload) }),
  deleteLeague: (leagueId) => request(`/api/leagues/${leagueId}`, { method: "DELETE" }),
  resyncLeague: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/sync`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season }),
    }),
  updateTeam: (leagueId, teamId, payload) =>
    request(`/api/leagues/${leagueId}/teams/${teamId}`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    }),
  addManualTeam: (leagueId, teamName) =>
    request(`/api/leagues/${leagueId}/manual_teams`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ team_name: teamName }),
    }),
  deleteManualTeam: (leagueId, teamId) =>
    request(`/api/leagues/${leagueId}/manual_teams/${teamId}`, { method: "DELETE" }),
  setRosterSlots: (leagueId, slots) =>
    request(`/api/leagues/${leagueId}/roster_slots`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ slots }),
    }),
  getSettings: (leagueId) => request(`/api/leagues/${leagueId}/settings`),
  getTeams: (leagueId) => request(`/api/leagues/${leagueId}/teams`),
  getRankings: (leagueId, scoringFormat, season) =>
    request(`/api/leagues/${leagueId}/rankings?scoring_format=${scoringFormat}&season=${season}`),
  getDraftPicks: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/draft_picks?season=${season}`),
  recordPick: (leagueId, playerId, season) =>
    request(`/api/leagues/${leagueId}/draft_picks`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ player_id: playerId, season }),
    }),
  editPick: (leagueId, pickId, playerId) =>
    request(`/api/leagues/${leagueId}/draft_picks/${pickId}`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ player_id: playerId }),
    }),
  undoPick: (leagueId, pickId) =>
    request(`/api/leagues/${leagueId}/draft_picks/${pickId}`, { method: "DELETE" }),
  clearPicks: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/draft_picks?season=${season}`, { method: "DELETE" }),
  updatePickNotes: (leagueId, pickId, notes) =>
    request(`/api/leagues/${leagueId}/draft_picks/${pickId}/notes`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ notes }),
    }),
  getPostDraft: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/post_draft?season=${season}`),
  completeDraft: (leagueId, season, scoringFormat) =>
    request(`/api/leagues/${leagueId}/post_draft/complete`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, scoring_format: scoringFormat }),
    }),
  reopenDraft: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/post_draft/complete?season=${season}`, { method: "DELETE" }),
  getDraftFinish: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/draft_finish?season=${season}`),
  syncDraftFinish: (leagueId, season) =>
    request(`/api/leagues/${leagueId}/draft_finish/sync`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season }),
    }),
  updatePickOutcome: (leagueId, pickId, outcome) =>
    request(`/api/leagues/${leagueId}/draft_picks/${pickId}/outcome`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ outcome }),
    }),
  updatePickFinishNotes: (leagueId, pickId, finishNotes) =>
    request(`/api/leagues/${leagueId}/draft_picks/${pickId}/finish_notes`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ finish_notes: finishNotes }),
    }),
  searchPlayers: (query, leagueId, season) =>
    request(`/api/players/search?q=${encodeURIComponent(query)}&league_id=${leagueId}&season=${season}`),
  setManualTag: (playerId, tag) =>
    request(`/api/players/${playerId}/manual_tag`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ tag }),
    }),
  setRoleTag: (playerId, tag) =>
    request(`/api/players/${playerId}/role_tag`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ tag }),
    }),
  getInSeason: (leagueId, view, season, week) =>
    request(
      `/api/leagues/${leagueId}/in_season?view=${view}&season=${season}` + (week ? `&week=${week}` : "")
    ),
  getTradeFinder: (leagueId, season) => request(`/api/leagues/${leagueId}/trade_finder?season=${season}`),
  getStartersAll: (season, week) => request(`/api/starters_all?season=${season}&week=${week}`),
  getScoreboard: (season, week) => request(`/api/scoreboard?season=${season}&week=${week}`),
  getExposure: () => request("/api/exposure"),
  getStartersExposure: () => request("/api/exposure/starters"),
  getSchedule: (season) => request(`/api/schedule?season=${season}`),
  getWlLeagueHistory: () => request("/api/wl/league_history"),
  getWlGames: (year) => request(`/api/wl/games?year=${year}`),
  getWlWeekly: (year) => request(`/api/wl/weekly?year=${year}`),
  getWlLeagues: (year) => request(`/api/wl/leagues?year=${year}`),
  getWlCloseGames: (year) => request(`/api/wl/close_games?year=${year}`),
  getWlAllTime: () => request("/api/wl/all_time"),
  getWlFinishes: () => request("/api/wl/finishes"),
  putWlMatchup: (payload) =>
    request("/api/wl/matchups", { method: "PUT", headers: JSON_HEADERS, body: JSON.stringify(payload) }),
  putWlGuillotineWeek: (payload) =>
    request("/api/wl/guillotine_weeks", { method: "PUT", headers: JSON_HEADERS, body: JSON.stringify(payload) }),
  syncRankings: (season, scoringFormat) =>
    request("/api/rankings/sync", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, scoring_format: scoringFormat }),
    }),
  getRankingsSyncStatus: (season, scoringFormat) =>
    request(`/api/rankings/sync_status?season=${season}&scoring_format=${scoringFormat}`),
  // league_id, not scoring_format: weekly has no superflex list, so the
  // server resolves this league's actual reception scoring itself rather
  // than trusting the draft board's superflex-aware format from the client.
  // all_formats: refresh every weekly format, not just this league's, so no
  // other league is left on stale rankings. leagueId only picks which
  // format's counts come back in the status line.
  syncWeeklyRankings: (season, week, leagueId) =>
    request("/api/rankings/sync_weekly", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, week, league_id: leagueId, all_formats: true }),
    }),
  getWeeklyRankingsSyncStatus: (season, week, leagueId) =>
    request(`/api/rankings/sync_status_weekly?season=${season}&week=${week}&league_id=${leagueId}`),
  // league_id, not scoring_format: ROS only has half_ppr/superflex (no
  // full_ppr/non_ppr versions exist), so the server resolves the right one
  // of those two from this league's own settings — same reasoning as
  // syncWeeklyRankings above.
  syncRosRankings: (season, leagueId) =>
    request("/api/rankings/sync_ros", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, league_id: leagueId, all_formats: true }),
    }),
  getRosRankingsSyncStatus: (season, leagueId) =>
    request(`/api/rankings/sync_status_ros?season=${season}&league_id=${leagueId}`),
  getSeason: (season) => request(`/api/season/${season}`),
  setSeasonWeek1: (season, week1StartDate) =>
    request(`/api/season/${season}`, {
      method: "PUT",
      headers: JSON_HEADERS,
      body: JSON.stringify({ week1_start_date: week1StartDate }),
    }),
  syncPlayerNews: () => request("/api/news/sync", { method: "POST" }),
  getNewsSyncStatus: () => request("/api/news/sync_status"),
  refreshAll: (season, week) =>
    request("/api/refresh_all", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, week }),
    }),
  refreshRosters: (season, week) =>
    request("/api/refresh_rosters", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ season, week }),
    }),
};
