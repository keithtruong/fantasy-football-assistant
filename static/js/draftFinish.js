import { api } from "./api.js";
import { positionColor } from "./positions.js";

/** Draft vs. Finish: where each pick was drafted at his position (RB3 = the
 * third RB this league took) against where he finished in season points
 * (weeks 1-17, this league's own scoring), plus Keith's own boom/bust marks
 * and season notes.
 * Same team x round board as Post-Draft. */
export async function renderDraftFinishTab(container, state, refresh) {
  const [data, teams, settings] = await Promise.all([
    api.getDraftFinish(state.leagueId, state.season),
    api.getTeams(state.leagueId),
    api.getSettings(state.leagueId),
  ]);

  container.appendChild(buildToolbar(data, state, refresh));

  if (!data.picks.length) {
    container.appendChild(hint("No picks recorded for this league yet. Enter the draft on the Draft or Grid tab first."));
    return;
  }
  if (!data.synced_at) {
    container.appendChild(
      hint("Sync season points to see where every pick finished. It reads each player's points from the league's platform.")
    );
  }

  const totalRounds = settings.roster_slots.reduce((sum, s) => sum + s.slot_count, 0) || 1;
  container.appendChild(buildBoard(data, teams, totalRounds, state));
}

function buildToolbar(data, state, refresh) {
  const bar = el("div", "post-draft-toolbar");

  const syncBtn = document.createElement("button");
  syncBtn.type = "button";
  syncBtn.className = "quick-pick-button";
  syncBtn.textContent = data.synced_at ? "Resync points" : "Sync season points";
  const status = el("span", "post-draft-status");
  status.setAttribute("role", "status");
  status.textContent = data.synced_at
    ? `Weeks 1-${data.through_week}, league scoring. Synced ${formatTimestamp(data.synced_at)}.` +
      (data.min_games ? ` Per-game ranks need ${data.min_games}+ games.` : "")
    : "";

  syncBtn.addEventListener("click", async () => {
    syncBtn.disabled = true;
    status.textContent = "Syncing season points…";
    try {
      await api.syncDraftFinish(state.leagueId, state.season);
      refresh();
    } catch (err) {
      status.textContent = `${err.message} Try again.`;
      syncBtn.disabled = false;
    }
  });

  bar.appendChild(syncBtn);
  bar.appendChild(status);
  return bar;
}

function buildBoard(data, teams, totalRounds, state) {
  const teamsByDraftPosition = [...teams].sort((a, b) => (a.draft_position || 0) - (b.draft_position || 0));

  const pickByRoundAndTeam = new Map();
  for (const pick of data.picks) pickByRoundAndTeam.set(`${pick.round}:${pick.team_id}`, pick);

  const scrollWrap = el("div", "grid-scroll");
  const table = el("table", "post-draft-grid finish-grid");

  const thead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  headerRow.appendChild(document.createElement("th"));
  const headers = new Map();
  for (const team of teamsByDraftPosition) {
    const th = buildTeamHeader(team);
    headers.set(team.team_id, th);
    headerRow.appendChild(th);
  }
  thead.appendChild(headerRow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (let round = 1; round <= totalRounds; round++) {
    const row = document.createElement("tr");
    const roundCell = document.createElement("td");
    roundCell.textContent = round;
    roundCell.className = "grid-round-label";
    row.appendChild(roundCell);
    for (const team of teamsByDraftPosition) {
      const pick = pickByRoundAndTeam.get(`${round}:${team.team_id}`);
      row.appendChild(buildPickCell(pick, data, state, () => updateTeamSummary(headers.get(team.team_id), team, data.picks)));
    }
    tbody.appendChild(row);
  }
  table.appendChild(tbody);

  for (const team of teamsByDraftPosition) updateTeamSummary(headers.get(team.team_id), team, data.picks);

  scrollWrap.appendChild(table);
  return scrollWrap;
}

function buildTeamHeader(team) {
  const th = document.createElement("th");
  th.className = "post-draft-team-header";
  if (team.is_mine) th.classList.add("my-team-col");
  const name = el("div", "post-draft-team-name");
  name.textContent = team.team_name;
  th.appendChild(name);
  th.appendChild(el("div", "post-draft-team-breakdown"));
  return th;
}

/** "Net +7 · 2 boom, 1 bust": the sum of finish-vs-drafted changes over the
 * team's picks with a finish, then Keith's own marks. Recomputed whenever a
 * mark changes. */
function updateTeamSummary(th, team, picks) {
  const teamPicks = picks.filter((p) => p.team_id === team.team_id);
  const withDelta = teamPicks.filter((p) => p.finish_delta != null);
  const net = withDelta.reduce((sum, p) => sum + p.finish_delta, 0);
  const booms = teamPicks.filter((p) => p.outcome === "boom").length;
  const busts = teamPicks.filter((p) => p.outcome === "bust").length;
  const parts = [];
  if (withDelta.length) parts.push(`Net ${signed(net)}`);
  parts.push(`${booms} boom, ${busts} bust`);
  const breakdown = th.querySelector(".post-draft-team-breakdown");
  breakdown.textContent = parts.join(" · ");
  breakdown.title = "Net = sum of (drafted position rank − finish rank). Higher means the team's picks beat where they were taken.";
}

function buildPickCell(pick, data, state, onOutcomeChange) {
  const cell = document.createElement("td");
  cell.className = "post-draft-cell finish-cell";
  if (!pick || !pick.player_id) {
    cell.classList.add("grid-cell-empty");
    return cell;
  }
  applyOutcomeClass(cell, pick.outcome);

  const playerLine = el("div", "post-draft-cell-player");
  const posChip = el("span", "position-chip grid-position-chip");
  posChip.textContent = pick.position || "?";
  posChip.style.backgroundColor = positionColor(pick.position);
  playerLine.appendChild(posChip);
  playerLine.appendChild(document.createTextNode(pick.full_name));
  cell.appendChild(playerLine);

  cell.appendChild(finishLine(pick, data));
  const ppg = ppgLine(pick, data);
  if (ppg) cell.appendChild(ppg);
  cell.appendChild(outcomeControls(cell, pick, state, onOutcomeChange));
  cell.appendChild(notesInput(pick, state));
  return cell;
}

/** Keith's end-of-season note on the pick, saved when the box loses focus.
 * Separate from the Post-Draft tab's draft-day note. */
function notesInput(pick, state) {
  const wrap = el("div", "finish-notes");
  const input = document.createElement("textarea");
  input.rows = 4;
  input.className = "post-draft-notes-input";
  input.placeholder = "Note…";
  input.setAttribute("aria-label", `Season note on ${pick.full_name}`);
  input.value = pick.finish_notes || "";
  const status = el("div", "finish-notes-status");
  status.setAttribute("role", "status");
  input.addEventListener("change", async () => {
    status.textContent = "";
    try {
      await api.updatePickFinishNotes(state.leagueId, pick.draft_pick_id, input.value);
      pick.finish_notes = input.value || null;
    } catch (err) {
      status.textContent = `Couldn't save the note: ${err.message} Edit it to try again.`;
    }
  });
  wrap.appendChild(input);
  wrap.appendChild(status);
  return wrap;
}

/** "RB3 → RB8  −5": drafted position rank, finish rank by total points, and
 * the change (positive = finished better than drafted). */
function finishLine(pick, data) {
  const line = el("div", "post-draft-cell-meta finish-line");
  const drafted = `${pick.position}${pick.drafted_pos_rank ?? "?"}`;

  if (!data.synced_at) {
    line.appendChild(span("post-draft-cell-pick", `Drafted ${drafted}`));
    return line;
  }
  if (!pick.in_pool) {
    const poolSize = data.pool_sizes[pick.position];
    const text = span("post-draft-cell-pick", `${drafted} → ${pick.position}${poolSize}+`);
    text.title =
      `Not among the top ${poolSize} ${pick.position}s by season points` +
      " (or his platform name didn't match this player).";
    line.appendChild(text);
    return line;
  }

  const ranks = span("post-draft-cell-pick", `${drafted} → ${pick.position}${pick.finish_rank}`);
  ranks.title = `${formatPoints(pick.finish_points)} pts` + (pick.games_played != null ? ` in ${pick.games_played} games` : "");
  line.appendChild(ranks);
  line.appendChild(deltaChip(pick.finish_delta, "Total points: drafted position rank minus finish rank"));
  return line;
}

/** "14.2/g · RB5  −2": points per game and its rank among players with
 * enough games. Hidden when there's no game count for this player. */
function ppgLine(pick, data) {
  if (!data.synced_at || !pick.in_pool || pick.ppg == null) return null;
  const line = el("div", "post-draft-cell-meta finish-line");
  const label = pick.ppg_rank != null ? `${pick.ppg.toFixed(1)}/g · ${pick.position}${pick.ppg_rank}` : `${pick.ppg.toFixed(1)}/g`;
  const text = span("post-draft-cell-pick", label);
  if (pick.ppg_rank == null) text.title = `No per-game rank: fewer than ${data.min_games} games`;
  line.appendChild(text);
  if (pick.ppg_delta != null) line.appendChild(deltaChip(pick.ppg_delta, "Per game: drafted position rank minus per-game rank"));
  return line;
}

function deltaChip(delta, title) {
  const chip = el("span", "tag-chip tag-neutral finish-delta");
  chip.textContent = delta === 0 ? "±0" : signed(delta);
  chip.title = title;
  return chip;
}

/** Boom and bust checkboxes, mutually exclusive; checking one clears the
 * other, unchecking clears the mark. */
function outcomeControls(cell, pick, state, onOutcomeChange) {
  const wrap = el("div", "finish-outcome");
  const boxes = {};
  for (const outcome of ["boom", "bust"]) {
    const label = el("label", "finish-outcome-option");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = pick.outcome === outcome;
    boxes[outcome] = box;
    box.addEventListener("change", async () => {
      const next = box.checked ? outcome : null;
      const previous = pick.outcome;
      setOutcome(cell, pick, boxes, next);
      try {
        await api.updatePickOutcome(state.leagueId, pick.draft_pick_id, next);
        onOutcomeChange();
      } catch (err) {
        setOutcome(cell, pick, boxes, previous);
        window.alert(`Couldn't save the mark: ${err.message}`);
      }
    });
    label.appendChild(box);
    label.appendChild(document.createTextNode(outcome === "boom" ? "Boom" : "Bust"));
    wrap.appendChild(label);
  }
  return wrap;
}

function setOutcome(cell, pick, boxes, outcome) {
  pick.outcome = outcome;
  boxes.boom.checked = outcome === "boom";
  boxes.bust.checked = outcome === "bust";
  applyOutcomeClass(cell, outcome);
}

function applyOutcomeClass(cell, outcome) {
  cell.classList.toggle("finish-cell-boom", outcome === "boom");
  cell.classList.toggle("finish-cell-bust", outcome === "bust");
}

function signed(n) {
  return n > 0 ? `+${n}` : `${n}`;
}

function formatPoints(points) {
  return Number(points).toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function formatTimestamp(sqliteDatetime) {
  const date = new Date(sqliteDatetime.replace(" ", "T") + "Z");
  return date.toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

function hint(text) {
  const p = el("p", "post-draft-hint");
  p.textContent = text;
  return p;
}

function span(className, text) {
  const node = el("span", className);
  node.textContent = text;
  return node;
}

function el(tag, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  return node;
}
