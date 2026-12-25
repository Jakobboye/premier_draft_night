const positions = {
  1: "GK",
  2: "DEF",
  3: "MID",
  4: "FWD",
};

const state = {
  games: [],
  game: null,
  gameweeks: [],
  teams: [],
  players: [],
  standings: [],
  lastSignature: "",
  searchTimer: null,
};

const elements = {
  notice: document.querySelector("#notice"),
  syncButton: document.querySelector("#sync-button"),
  createForm: document.querySelector("#create-game-form"),
  gameName: document.querySelector("#game-name"),
  gameweek: document.querySelector("#gameweek"),
  createGameButton: document.querySelector("#create-game-button"),
  gameList: document.querySelector("#game-list"),
  gamePanel: document.querySelector("#game-panel"),
  dataAge: document.querySelector("#data-age"),
};

function endpoint(path) {
  return new URL(path, document.baseURI);
}

async function api(path, options = {}) {
  const response = await fetch(endpoint(path), {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : {};
  if (!response.ok) {
    throw new Error(payload.detail || `Request failed (${response.status}).`);
  }
  return payload;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function showNotice(message, isError = false) {
  elements.notice.textContent = message;
  elements.notice.classList.toggle("error", isError);
  elements.notice.hidden = false;
  window.clearTimeout(showNotice.timer);
  showNotice.timer = window.setTimeout(() => {
    elements.notice.hidden = true;
  }, isError ? 8000 : 4500);
}

async function withNotice(action, successMessage) {
  try {
    const result = await action();
    if (successMessage) showNotice(successMessage);
    return result;
  } catch (error) {
    showNotice(error.message, true);
    return null;
  }
}

function renderGameList() {
  elements.gameList.innerHTML = "";
  if (!state.games.length) {
    elements.gameList.append(document.querySelector("#empty-state-template").content.cloneNode(true));
    return;
  }
  for (const game of state.games) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "game-card";
    const progress = game.status === "setup"
      ? `${game.participantCount} participants`
      : `${game.pickCount}/${game.participantCount * 11} picks`;
    button.innerHTML = `
      <strong>${escapeHtml(game.name)}</strong>
      <span class="muted">Gameweek ${game.gameweek}</span>
      <span>${escapeHtml(progress)}</span>
      <span class="badge">${escapeHtml(game.status)}</span>
    `;
    button.addEventListener("click", () => loadGame(game.id));
    elements.gameList.append(button);
  }
}

function renderGameweekSelect() {
  const current = elements.gameweek.value;
  elements.gameweek.innerHTML = state.gameweeks.length
    ? '<option value="">Choose a gameweek</option>'
    : '<option value="">FPL data unavailable</option>';
  for (const gameweek of state.gameweeks) {
    const option = document.createElement("option");
    option.value = gameweek.id;
    const tag = gameweek.isCurrent ? " (current)" : gameweek.isNext ? " (next)" : "";
    option.textContent = `${gameweek.name}${tag}`;
    elements.gameweek.append(option);
  }
  if (state.gameweeks.some((item) => String(item.id) === current)) {
    elements.gameweek.value = current;
  } else {
    const selected = state.gameweeks.find((item) => item.isCurrent)
      || state.gameweeks.find((item) => item.isNext);
    if (selected) elements.gameweek.value = selected.id;
  }
  elements.gameweek.disabled = !state.gameweeks.length;
  elements.createGameButton.disabled = !elements.gameweek.value;
}

async function syncData() {
  elements.syncButton.disabled = true;
  elements.syncButton.textContent = "Syncing...";
  const result = await withNotice(
    () => api("api/fpl/sync", { method: "POST" }),
    "FPL player, club, and gameweek data synchronized."
  );
  elements.syncButton.disabled = false;
  elements.syncButton.textContent = "Sync FPL data";
  if (!result) return;
  elements.dataAge.textContent = `Last sync ${formatDate(result.syncedAt)}`;
  await loadReferenceData();
}

async function loadReferenceData() {
  let [gameweeks, teams] = await Promise.all([
    api("api/fpl/gameweeks"),
    api("api/fpl/teams"),
  ]);
  if (!gameweeks.length) {
    await api("api/fpl/sync", { method: "POST" });
    [gameweeks, teams] = await Promise.all([
      api("api/fpl/gameweeks"),
      api("api/fpl/teams"),
    ]);
  }
  state.gameweeks = gameweeks;
  state.teams = teams;
  renderGameweekSelect();
}

async function loadGames() {
  state.games = await api("api/games");
  renderGameList();
}

async function loadGame(gameId) {
  state.game = await api(`api/games/${encodeURIComponent(gameId)}`);
  state.lastSignature = gameSignature(state.game);
  state.standings = state.game.status === "complete"
    ? await api(`api/games/${encodeURIComponent(gameId)}/standings`)
    : [];
  elements.gamePanel.hidden = false;
  await renderGame();
  elements.gamePanel.scrollIntoView({ behavior: "smooth", block: "start" });
}

function gameSignature(game) {
  return `${game.id}:${game.status}:${game.draft.completedPicks}:${game.participants.length}:${game.scoresSyncedAt || ""}`;
}

async function renderGame() {
  if (!state.game) return;
  const game = state.game;
  if (game.status === "setup") {
    renderSetup(game);
  } else if (game.status === "drafting") {
    renderDraft(game);
    await loadPlayers();
  } else {
    renderResults(game);
  }
}

function gameHeading(game) {
  return `
    <div class="game-title-row">
      <div>
        <p class="eyebrow">GAMEWEEK ${game.gameweek}</p>
        <h2>${escapeHtml(game.name)}</h2>
      </div>
      <span class="badge">${escapeHtml(game.status)}</span>
    </div>
  `;
}

function renderSetup(game) {
  elements.gamePanel.innerHTML = `
    ${gameHeading(game)}
    <div class="participant-setup">
      <div>
        <h3>Add participants</h3>
        <form id="participant-form">
          <label>
            Participant name
            <input id="participant-name" maxlength="80" autocomplete="off" required>
          </label>
          <button class="button button-primary" type="submit">Add participant</button>
        </form>
        <p class="muted">Draft order is the order participants appear below. At least two are required.</p>
      </div>
      <div>
        <h3>Draft order</h3>
        <div id="participant-list" class="participant-list">
          ${game.participants.map((participant, index) => `
            <div class="participant-card participant-row">
              <span class="order-number">${index + 1}</span>
              <strong>${escapeHtml(participant.name)}</strong>
              <span class="row-actions">
                <button class="button button-secondary button-small move-up" data-index="${index}" type="button" ${index === 0 ? "disabled" : ""} aria-label="Move ${escapeHtml(participant.name)} up">Up</button>
                <button class="button button-secondary button-small move-down" data-index="${index}" type="button" ${index === game.participants.length - 1 ? "disabled" : ""} aria-label="Move ${escapeHtml(participant.name)} down">Down</button>
                <button class="button button-danger button-small remove-participant" data-id="${participant.id}" type="button">Remove</button>
              </span>
            </div>
          `).join("")}
        </div>
      </div>
    </div>
    <button id="start-draft" class="button button-accent" type="button" ${game.participants.length < 2 ? "disabled" : ""}>Start snake draft</button>
  `;

  document.querySelector("#participant-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = document.querySelector("#participant-name");
    const result = await withNotice(
      () => api(`api/games/${game.id}/participants`, {
        method: "POST",
        body: JSON.stringify({ name: input.value }),
      }),
      "Participant added."
    );
    if (result) updateSelectedGame(result);
  });
  document.querySelectorAll(".remove-participant").forEach((button) => {
    button.addEventListener("click", async () => {
      const result = await withNotice(() => api(
        `api/games/${game.id}/participants/${button.dataset.id}`,
        { method: "DELETE" }
      ));
      if (result) updateSelectedGame(result);
    });
  });
  document.querySelectorAll(".move-up, .move-down").forEach((button) => {
    button.addEventListener("click", async () => {
      const ids = game.participants.map((participant) => participant.id);
      const index = Number(button.dataset.index);
      const target = button.classList.contains("move-up") ? index - 1 : index + 1;
      [ids[index], ids[target]] = [ids[target], ids[index]];
      const result = await withNotice(() => api(
        `api/games/${game.id}/participants/order`,
        { method: "PUT", body: JSON.stringify({ participant_ids: ids }) }
      ));
      if (result) updateSelectedGame(result);
    });
  });
  document.querySelector("#start-draft").addEventListener("click", async () => {
    const result = await withNotice(
      () => api(`api/games/${game.id}/start`, { method: "POST" }),
      "The draft has started."
    );
    if (result) updateSelectedGame(result);
  });
}

function renderDraft(game) {
  const current = game.participants.find(
    (participant) => participant.id === game.draft.currentParticipantId
  );
  elements.gamePanel.innerHTML = `
    ${gameHeading(game)}
    <div class="draft-header turn-banner">
      <div>
        <p class="eyebrow">ROUND ${game.draft.turn?.round || 11} · PICK ${game.draft.turn?.pickNumber || game.draft.completedPicks}</p>
        <h2>${escapeHtml(current?.name || "Draft")} is on the clock</h2>
      </div>
      <strong>${game.draft.completedPicks}/${game.draft.totalPicks} players selected</strong>
    </div>
    <div class="draft-controls">
      <label>
        Search
        <input id="player-search" type="search" placeholder="Player or club">
      </label>
      <label>
        Position
        <select id="position-filter">
          <option value="">All</option>
          <option value="1">GK</option>
          <option value="2">DEF</option>
          <option value="3">MID</option>
          <option value="4">FWD</option>
        </select>
      </label>
      <label>
        Club
        <select id="team-filter">
          <option value="">All clubs</option>
          ${state.teams.map((team) => `<option value="${team.id}">${escapeHtml(team.name)}</option>`).join("")}
        </select>
      </label>
    </div>
    <div class="draft-layout">
      <div class="panel player-table-wrap">
        <table class="player-table">
          <thead>
            <tr><th>Player</th><th>Club</th><th>Position</th><th>Status</th><th></th></tr>
          </thead>
          <tbody id="player-results"><tr><td colspan="5">Loading players...</td></tr></tbody>
        </table>
      </div>
      <aside class="roster-list">
        ${game.participants.map((participant) => renderRoster(participant, participant.id === game.draft.currentParticipantId)).join("")}
      </aside>
    </div>
  `;

  const searchInput = document.querySelector("#player-search");
  searchInput.addEventListener("input", () => {
    window.clearTimeout(state.searchTimer);
    state.searchTimer = window.setTimeout(loadPlayers, 250);
  });
  document.querySelector("#position-filter").addEventListener("change", loadPlayers);
  document.querySelector("#team-filter").addEventListener("change", loadPlayers);
}

function renderRoster(participant, isActive) {
  return `
    <section class="roster-card ${isActive ? "active" : ""}">
      <div class="roster-header">
        <strong>${escapeHtml(participant.name)}</strong>
        <span class="muted">${participant.picks.length}/11</span>
      </div>
      <ol class="pick-list">
        ${participant.picks.length
          ? participant.picks.map((pick) => `<li><span>${positions[pick.player.position]} ${escapeHtml(pick.player.webName)}</span><span>${escapeHtml(pick.player.teamShortName)}</span></li>`).join("")
          : '<li class="muted">No picks yet</li>'}
      </ol>
    </section>
  `;
}

async function loadPlayers() {
  if (!state.game || state.game.status !== "drafting") return;
  const query = document.querySelector("#player-search")?.value || "";
  const position = document.querySelector("#position-filter")?.value || "";
  const teamId = document.querySelector("#team-filter")?.value || "";
  const params = new URLSearchParams({ query });
  if (position) params.set("position", position);
  if (teamId) params.set("team_id", teamId);
  const players = await api(`api/games/${state.game.id}/players?${params}`);
  state.players = players;
  renderPlayers(players);
}

function renderPlayers(players) {
  const body = document.querySelector("#player-results");
  if (!body) return;
  if (!players.length) {
    body.innerHTML = '<tr><td colspan="5">No players match those filters.</td></tr>';
    return;
  }
  body.innerHTML = players.slice(0, 200).map((player) => `
    <tr>
      <td><strong>${escapeHtml(player.webName)}</strong><span class="player-meta">${escapeHtml(player.news || `${player.firstName} ${player.secondName}`)}</span></td>
      <td>${escapeHtml(player.teamName)}</td>
      <td><span class="position-pill">${positions[player.position]}</span></td>
      <td>${player.isDrafted ? "Drafted" : escapeHtml(player.status.toUpperCase())}</td>
      <td><button class="button button-primary button-small pick-player" data-player-id="${player.id}" type="button" ${player.isDrafted ? "disabled" : ""}>Pick</button></td>
    </tr>
  `).join("");
  body.querySelectorAll(".pick-player").forEach((button) => {
    button.addEventListener("click", async () => {
      const player = state.players.find((item) => item.id === Number(button.dataset.playerId));
      if (!window.confirm(`Draft ${player.webName} for ${state.game.participants.find((item) => item.id === state.game.draft.currentParticipantId)?.name}?`)) return;
      button.disabled = true;
      const result = await withNotice(
        () => api(`api/games/${state.game.id}/picks`, {
          method: "POST",
          body: JSON.stringify({ player_id: player.id }),
        }),
        `${player.webName} drafted.`
      );
      if (result) updateSelectedGame(result);
      else button.disabled = false;
    });
  });
}

function renderResults(game) {
  elements.gamePanel.innerHTML = `
    ${gameHeading(game)}
    <div class="section-heading">
      <div>
        <h2>Standings</h2>
        <p class="muted">Official FPL points ${game.scoresSyncedAt ? `last synchronized ${formatDate(game.scoresSyncedAt)}` : "have not been synchronized yet"}.</p>
      </div>
      <button id="refresh-scores" class="button button-accent" type="button">Refresh gameweek points</button>
    </div>
    <div class="score-grid">
      ${state.standings.map((standing) => `
        <section class="score-card">
          <div class="score-header">
            <div><span class="rank">#${standing.rank}</span><h3>${escapeHtml(standing.participantName)}</h3></div>
            <span class="total-points">${standing.points} pts</span>
          </div>
          <ol class="pick-list">
            ${standing.picks.map((pick) => `<li><span>${escapeHtml(pick.player.webName)}</span><strong>${pick.points}</strong></li>`).join("")}
          </ol>
        </section>
      `).join("")}
    </div>
  `;
  document.querySelector("#refresh-scores").addEventListener("click", async () => {
    const button = document.querySelector("#refresh-scores");
    button.disabled = true;
    button.textContent = "Refreshing...";
    const result = await withNotice(
      () => api(`api/games/${game.id}/scores/refresh`, { method: "POST" }),
      "Official gameweek points updated."
    );
    if (result) {
      state.game = result.state;
      state.standings = await api(`api/games/${game.id}/standings`);
      renderResults(state.game);
    } else {
      button.disabled = false;
      button.textContent = "Refresh gameweek points";
    }
  });
}

function updateSelectedGame(game) {
  state.game = game;
  state.lastSignature = gameSignature(game);
  elements.gamePanel.hidden = false;
  if (game.status === "complete") {
    api(`api/games/${game.id}/standings`).then((standings) => {
      state.standings = standings;
      renderGame();
    });
  } else {
    renderGame();
  }
  loadGames();
}

function formatDate(value) {
  if (!value) return "not available";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

elements.createForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = await withNotice(
    () => api("api/games", {
      method: "POST",
      body: JSON.stringify({
        name: elements.gameName.value,
        gameweek: Number(elements.gameweek.value),
      }),
    }),
    "Game created."
  );
  if (result) {
    elements.gameName.value = "";
    updateSelectedGame(result);
  }
});

elements.syncButton.addEventListener("click", syncData);
elements.gameweek.addEventListener("change", () => {
  elements.createGameButton.disabled = !elements.gameweek.value;
});

setInterval(async () => {
  if (!state.game) return;
  try {
    const game = await api(`api/games/${state.game.id}`);
    const signature = gameSignature(game);
    if (signature !== state.lastSignature) {
      updateSelectedGame(game);
    }
  } catch (error) {
    console.warn(error.message);
  }
}, 4000);

Promise.all([loadReferenceData(), loadGames()])
  .catch((error) => showNotice(error.message, true));

