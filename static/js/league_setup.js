(function () {
  const root = document.getElementById("league-setup-root");
  if (!root || !window.FMCLeague) return;

  const L = window.FMCLeague;
  const leagueId = root.getAttribute("data-league-id");
  const state = {
    targetCount: parseInt(root.getAttribute("data-target-count"), 10) || 6,
    teamsConfirmed: root.getAttribute("data-teams-confirmed") === "true",
    gender: root.getAttribute("data-league-gender") || "men",
    teamType: root.getAttribute("data-league-team-type") || "club",
    minStrength: root.getAttribute("data-league-min-strength") || "0.5",
    maxStrength: root.getAttribute("data-league-max-strength") || "5.0",
    country: root.getAttribute("data-league-country") || "",
    division: root.getAttribute("data-league-division") || "",
    participants: [],
    activeTab: "random",
    isBusy: false,
  };

  try {
    const rawJson = document.getElementById("initial-participants-data");
    state.participants = rawJson ? JSON.parse(rawJson.textContent || "[]") : [];
  } catch (_) {
    state.participants = [];
  }

  const feedbackEl = document.getElementById("setup-feedback");
  const tabBtns = Array.from(document.querySelectorAll("[data-selection-tab]"));
  const randomPanel = document.getElementById("panel-random-selection");
  const manualPanel = document.getElementById("panel-manual-selection");
  const randomizeBtn = document.getElementById("randomize-teams-btn");
  const manualSearchInput = document.getElementById("manual-team-search");
  const manualAllEligibleToggle = document.getElementById("manual-all-eligible-toggle");
  const manualCountrySelect = document.getElementById("manual-country-filter");
  const manualDivisionSelect = document.getElementById("manual-division-filter");
  const manualResultsCount = document.getElementById("manual-results-count");
  const manualResultsContainer = document.getElementById("manual-search-results");
  const selectedGrid = document.getElementById("selected-teams-grid");
  const rosterCountPill = document.getElementById("roster-count-pill");
  const rosterSubtitle = document.getElementById("roster-subtitle");
  const confirmationStatus = document.getElementById("confirmation-status-text");
  const confirmBtn = document.getElementById("confirm-teams-btn");
  const unlockBtn = document.getElementById("unlock-teams-btn");
  const generateBtn = document.getElementById("generate-fixtures-btn");
  const stepTeamsBadge = document.getElementById("step-badge-teams");
  const stepFixturesBadge = document.getElementById("step-badge-fixtures");

  const editConfigForm = document.getElementById("edit-config-form");
  const editMinSelect = document.getElementById("edit-min-strength");
  const editMaxSelect = document.getElementById("edit-max-strength");
  const editGenderSelect = document.getElementById("edit-gender");
  const editTypeSelect = document.getElementById("edit-team-type");
  const editCountrySelect = document.getElementById("edit-country");
  const editDivisionSelect = document.getElementById("edit-division");

  // Populate star rating selects in edit drawer
  const STAR_STEPS = ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0", "3.5", "4.0", "4.5", "5.0"];
  if (editMinSelect && editMaxSelect) {
    editMinSelect.innerHTML = STAR_STEPS.map(function (s) {
      return '<option value="' + s + '"' + (s === state.minStrength ? " selected" : "") + ">" + s + "★</option>";
    }).join("");
    editMaxSelect.innerHTML = STAR_STEPS.map(function (s) {
      return '<option value="' + s + '"' + (s === state.maxStrength ? " selected" : "") + ">" + s + "★</option>";
    }).join("");
  }

  function showFeedback(message, isError) {
    if (!feedbackEl) return;
    if (!message) {
      feedbackEl.classList.add("hidden");
      return;
    }
    feedbackEl.textContent = message;
    feedbackEl.classList.remove(
      "hidden",
      "border-cyan-400/40",
      "bg-cyan-500/10",
      "text-cyan-200",
      "border-rose-400/40",
      "bg-rose-500/10",
      "text-rose-200"
    );
    if (isError) {
      feedbackEl.classList.add("border-rose-400/40", "bg-rose-500/10", "text-rose-200");
    } else {
      feedbackEl.classList.add("border-cyan-400/40", "bg-cyan-500/10", "text-cyan-200");
    }
  }

  function renderSelectedRoster() {
    const count = state.participants.length;
    if (rosterCountPill) {
      rosterCountPill.textContent = count + " / " + state.targetCount + " Selected";
    }
    if (rosterSubtitle) {
      rosterSubtitle.textContent = state.teamsConfirmed
        ? "Participating teams confirmed. Click Generate Fixtures to create the schedule."
        : "Select " + state.targetCount + " unique teams, then confirm before generating fixtures.";
    }

    if (randomizeBtn) {
      randomizeBtn.disabled = state.teamsConfirmed;
      const lockedCount = state.participants.filter(function (p) { return p.is_locked; }).length;
      randomizeBtn.textContent = lockedCount > 0 ? "Randomize Unlocked Teams (" + lockedCount + " Locked)" : "Randomize Teams";
    }

    if (confirmBtn && unlockBtn && generateBtn && confirmationStatus) {
      if (state.teamsConfirmed) {
        confirmBtn.classList.add("hidden");
        unlockBtn.classList.remove("hidden");
        generateBtn.classList.remove("hidden");
        confirmationStatus.innerHTML =
          '<span class="text-emerald-300 font-semibold">Teams confirmed! Ready to generate fixtures.</span>';
      } else {
        confirmBtn.classList.remove("hidden");
        confirmBtn.disabled = count !== state.targetCount;
        unlockBtn.classList.add("hidden");
        generateBtn.classList.add("hidden");
        confirmationStatus.textContent =
          count === state.targetCount
            ? "All " + state.targetCount + " teams selected. Click Confirm Participating Teams to continue."
            : "Select " + (state.targetCount - count) + " more team(s) or use Random Selection.";
      }
    }

    if (stepTeamsBadge && stepFixturesBadge) {
      if (state.teamsConfirmed) {
        stepTeamsBadge.className = "px-3 py-1 rounded-full border border-emerald-400/40 bg-emerald-500/10 text-emerald-200";
        stepFixturesBadge.className = "px-3 py-1 rounded-full pill-active-gold font-semibold";
      } else {
        stepTeamsBadge.className = "px-3 py-1 rounded-full pill-active-gold font-semibold";
        stepFixturesBadge.className = "px-3 py-1 rounded-full border border-white/10 bg-slate-950/70 text-slate-400";
      }
    }

    if (!selectedGrid) return;

    let cardsHtml = state.participants
      .map(function (p, idx) {
        const t = p.team;
        const glowClass = t.gender === "men" ? "team-card-men" : "team-card-women";
        const lockActiveCls = p.is_locked
          ? "border-secondary/60 bg-secondary/15 text-secondary"
          : "border-white/15 bg-slate-900/80 text-slate-300 hover:border-cyan-400/40 hover:text-white";
        const disabledAttr = state.teamsConfirmed ? " disabled" : "";

        return (
          '<div class="hud-card rounded-2xl border p-4 flex flex-col justify-between gap-3 ' +
          glowClass +
          '" data-participant-team-id="' +
          t.id +
          '">' +
          '<div class="flex items-start justify-between gap-2">' +
          '<span class="text-[10px] font-mono uppercase tracking-wider text-slate-400">Slot #' +
          (idx + 1) +
          "</span>" +
          (p.is_locked
            ? '<span class="text-[10px] font-mono font-semibold uppercase px-2 py-0.5 rounded-full bg-secondary/20 border border-secondary/50 text-secondary">Locked</span>'
            : "") +
          "</div>" +
          '<div class="flex flex-col items-center text-center gap-2">' +
          L.renderTeamCrest(t, "w-14 h-14") +
          '<div class="w-full">' +
          '<p class="text-sm font-bold text-white truncate">' +
          L.escapeHtml(t.name) +
          "</p>" +
          '<p class="text-xs text-slate-300 truncate">' +
          L.escapeHtml(t.country) +
          "</p>" +
          '<p class="text-[11px] text-slate-400 truncate">' +
          L.escapeHtml(t.division) +
          "</p>" +
          "</div>" +
          "<div>" +
          L.renderStarRating(t.strength, "sel-" + t.id, "w-3.5 h-3.5") +
          "</div>" +
          "</div>" +
          (state.teamsConfirmed
            ? '<div class="pt-2 border-t border-white/10 text-center text-[11px] font-mono text-emerald-300">Confirmed</div>'
            : '<div class="pt-2 border-t border-white/10 flex items-center justify-between gap-1.5">' +
              '<button type="button" data-action="toggle-lock" data-team-id="' +
              t.id +
              '" data-locked="' +
              String(p.is_locked) +
              '"' +
              disabledAttr +
              ' class="px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors cursor-pointer ' +
              lockActiveCls +
              '">' +
              (p.is_locked ? "Unlock" : "Lock") +
              "</button>" +
              '<button type="button" data-action="replace-team" data-team-id="' +
              t.id +
              '"' +
              (p.is_locked ? " disabled" : "") +
              ' class="px-2.5 py-1 rounded-full text-[11px] font-semibold border border-cyan-400/30 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer">Replace</button>' +
              '<button type="button" data-action="remove-team" data-team-id="' +
              t.id +
              '" aria-label="Remove ' +
              L.escapeHtml(t.name) +
              '" class="px-2.5 py-1 rounded-full text-[11px] font-semibold border border-white/15 text-slate-300 hover:border-rose-400/50 hover:text-rose-300 cursor-pointer">×</button>' +
              "</div>") +
          "</div>"
        );
      })
      .join("");

    // Render remaining open placeholder slots
    for (let s = count; s < state.targetCount; s += 1) {
      cardsHtml +=
        '<div class="hud-card rounded-2xl border border-dashed border-cyan-400/20 p-4 flex flex-col items-center justify-center gap-2 min-h-[195px] text-center opacity-75">' +
        '<div class="w-12 h-12 rounded-full border border-cyan-400/25 bg-slate-950/70 flex items-center justify-center text-cyan-300 font-mono font-bold">?</div>' +
        '<p class="text-xs font-mono uppercase tracking-wider text-slate-400">Open Slot #' +
        (s + 1) +
        "</p>" +
        '<p class="text-[11px] text-slate-500">Use Randomize or Manual Selection</p>' +
        "</div>";
    }

    selectedGrid.innerHTML = cardsHtml;
  }

  let searchTimer = null;
  async function loadManualSearchResults() {
    if (!manualResultsContainer) return;
    const query = manualSearchInput ? manualSearchInput.value.trim() : "";
    const allEligible = manualAllEligibleToggle ? manualAllEligibleToggle.checked : false;
    const country = manualCountrySelect ? manualCountrySelect.value : "";
    const division = manualDivisionSelect && !manualDivisionSelect.disabled ? manualDivisionSelect.value : "";

    const qs = new URLSearchParams({
      q: query,
      all_eligible: allEligible ? "true" : "false",
      limit: "80",
    });
    if (allEligible) {
      qs.set("country", country);
      qs.set("division", division);
    } else if (country !== state.country || division !== state.division) {
      if (country) qs.set("country", country);
      if (division) qs.set("division", division);
    }

    try {
      const resp = await fetch("/api/leagues/" + leagueId + "/eligible-teams/?" + qs.toString(), {
        credentials: "same-origin",
      });
      if (!resp.ok) return;
      const data = await resp.json();
      const teams = data.teams || [];
      if (manualResultsCount) {
        manualResultsCount.textContent = data.total_count + " match(es)";
      }

      if (teams.length === 0) {
        manualResultsContainer.innerHTML =
          '<div class="rounded-xl border border-white/10 bg-slate-950/60 p-5 text-center text-xs text-slate-400">No teams match your search. Try checking "Browse all" above.</div>';
        return;
      }

      const selectedIds = new Set(state.participants.map(function (p) { return p.team_id; }));
      const isFull = state.participants.length >= state.targetCount;

      manualResultsContainer.innerHTML = teams
        .map(function (t, idx) {
          const alreadySelected = selectedIds.has(t.id);
          const btnDisabled = state.teamsConfirmed || alreadySelected || isFull;
          const btnLabel = alreadySelected ? "Selected" : isFull ? "Full" : "+ Add";
          const btnCls = alreadySelected
            ? "border-emerald-400/35 bg-emerald-500/15 text-emerald-200"
            : "border-cyan-400/40 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25";

          return (
            '<div class="flex items-center justify-between gap-2.5 rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2">' +
            '<div class="flex items-center gap-2.5 min-w-0">' +
            L.renderTeamCrest(t, "w-9 h-9") +
            '<div class="min-w-0">' +
            '<p class="text-xs font-semibold text-white truncate">' +
            L.escapeHtml(t.name) +
            "</p>" +
            '<p class="text-[11px] text-slate-400 truncate">' +
            L.escapeHtml(t.country) +
            " · " +
            L.escapeHtml(t.division) +
            "</p>" +
            '<div class="mt-0.5">' +
            L.renderStarRating(t.strength, "man-" + t.id + "-" + idx, "w-3 h-3") +
            "</div>" +
            "</div>" +
            "</div>" +
            '<button type="button" data-add-team-id="' +
            t.id +
            '"' +
            (btnDisabled ? " disabled" : "") +
            ' class="shrink-0 px-3 py-1 rounded-full text-[11px] font-semibold border transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ' +
            btnCls +
            '">' +
            btnLabel +
            "</button>" +
            "</div>"
          );
        })
        .join("");
    } catch (_) {
      // Ignore transient error
    }
  }

  function applyParticipantsPayload(data, successMessage) {
    state.participants = data.participants || [];
    if (typeof data.target_count === "number") state.targetCount = data.target_count;
    if (typeof data.teams_confirmed === "boolean") state.teamsConfirmed = data.teams_confirmed;
    renderSelectedRoster();
    if (state.activeTab === "manual") {
      loadManualSearchResults();
    }
    if (successMessage) {
      showFeedback(successMessage, false);
    } else {
      showFeedback("", false);
    }
  }

  tabBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const tab = btn.getAttribute("data-selection-tab");
      state.activeTab = tab;
      tabBtns.forEach(function (b) {
        const active = b === btn;
        b.setAttribute("aria-selected", String(active));
        b.classList.toggle("pill-active-gold", active);
        b.classList.toggle("text-slate-300", !active);
      });
      if (randomPanel) randomPanel.classList.toggle("hidden", tab !== "random");
      if (manualPanel) manualPanel.classList.toggle("hidden", tab !== "manual");
      if (tab === "manual") loadManualSearchResults();
    });
  });

  if (randomizeBtn) {
    randomizeBtn.addEventListener("click", async function () {
      if (state.isBusy || state.teamsConfirmed) return;
      state.isBusy = true;
      randomizeBtn.disabled = true;
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/select-random/", {});
        if (!res.ok || !res.data.success) {
          showFeedback(res.data.error_message || "Could not randomize teams.", true);
        } else {
          applyParticipantsPayload(res.data, "Selected " + res.data.selected_count + " unique teams randomly.");
        }
      } finally {
        state.isBusy = false;
        renderSelectedRoster();
      }
    });
  }

  if (selectedGrid) {
    selectedGrid.addEventListener("click", async function (event) {
      const btn = event.target.closest("[data-action]");
      if (!btn || state.isBusy || state.teamsConfirmed) return;
      const action = btn.getAttribute("data-action");
      const teamId = parseInt(btn.getAttribute("data-team-id"), 10);
      state.isBusy = true;

      try {
        if (action === "toggle-lock") {
          const wasLocked = btn.getAttribute("data-locked") === "true";
          const res = await L.apiPost("/api/leagues/" + leagueId + "/toggle-lock/", {
            team_id: teamId,
            is_locked: !wasLocked,
          });
          if (res.ok && res.data.success) {
            applyParticipantsPayload(res.data, "");
          } else {
            showFeedback(res.data.error_message || "Could not update lock state.", true);
          }
        } else if (action === "replace-team") {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/replace-team/", {
            team_id: teamId,
          });
          if (res.ok && res.data.success) {
            applyParticipantsPayload(res.data, "Replaced team with a new eligible team.");
          } else {
            showFeedback(res.data.error_message || "Could not replace team.", true);
          }
        } else if (action === "remove-team") {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/remove-team/", {
            team_id: teamId,
          });
          if (res.ok && res.data.success) {
            applyParticipantsPayload(res.data, "Removed team from roster.");
          } else {
            showFeedback(res.data.error_message || "Could not remove team.", true);
          }
        }
      } finally {
        state.isBusy = false;
      }
    });
  }

  if (manualResultsContainer) {
    manualResultsContainer.addEventListener("click", async function (event) {
      const btn = event.target.closest("[data-add-team-id]");
      if (!btn || state.isBusy || state.teamsConfirmed) return;
      const teamId = parseInt(btn.getAttribute("data-add-team-id"), 10);
      state.isBusy = true;
      btn.disabled = true;
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/add-team/", {
          team_id: teamId,
        });
        if (res.ok && res.data.success) {
          applyParticipantsPayload(res.data, "Team added to league roster.");
        } else {
          showFeedback(res.data.error_message || "Could not add team.", true);
          btn.disabled = false;
        }
      } finally {
        state.isBusy = false;
      }
    });
  }

  if (manualSearchInput) {
    manualSearchInput.addEventListener("input", function () {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadManualSearchResults, 180);
    });
  }
  if (manualAllEligibleToggle) {
    manualAllEligibleToggle.addEventListener("change", loadManualSearchResults);
  }
  if (manualCountrySelect) {
    manualCountrySelect.addEventListener("change", async function () {
      await L.refreshFilterDropdowns(state.gender, state.teamType, manualCountrySelect, manualDivisionSelect, true);
      loadManualSearchResults();
    });
  }
  if (manualDivisionSelect) {
    manualDivisionSelect.addEventListener("change", loadManualSearchResults);
  }

  if (confirmBtn) {
    confirmBtn.addEventListener("click", async function () {
      if (state.isBusy) return;
      state.isBusy = true;
      confirmBtn.disabled = true;
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/confirm-teams/", {});
        if (res.ok && res.data.success) {
          applyParticipantsPayload(res.data, "Participating teams confirmed! You can now generate fixtures.");
        } else {
          showFeedback(res.data.error_message || "Could not confirm participating teams.", true);
        }
      } finally {
        state.isBusy = false;
        renderSelectedRoster();
      }
    });
  }

  if (unlockBtn) {
    unlockBtn.addEventListener("click", async function () {
      if (state.isBusy) return;
      state.isBusy = true;
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/unlock-teams/", {});
        if (res.ok && res.data.success) {
          applyParticipantsPayload(res.data, "Team selection unlocked for edits.");
        } else {
          showFeedback(res.data.error_message || "Could not unlock teams.", true);
        }
      } finally {
        state.isBusy = false;
        renderSelectedRoster();
      }
    });
  }

  if (generateBtn) {
    generateBtn.addEventListener("click", async function () {
      if (state.isBusy) return;
      state.isBusy = true;
      generateBtn.disabled = true;
      generateBtn.textContent = "Generating Fixtures...";
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/generate-fixtures/", {});
        if (res.ok && res.data.success) {
          window.location.href = res.data.redirect_url;
        } else {
          showFeedback(res.data.error_message || "Could not generate fixtures.", true);
          generateBtn.disabled = false;
          generateBtn.textContent = "Generate Fixtures →";
          state.isBusy = false;
        }
      } catch (_) {
        showFeedback("Network error while generating fixtures.", true);
        generateBtn.disabled = false;
        generateBtn.textContent = "Generate Fixtures →";
        state.isBusy = false;
      }
    });
  }

  // Draft Config Editor
  if (editGenderSelect && editTypeSelect && editCountrySelect && editDivisionSelect) {
    editGenderSelect.addEventListener("change", function () {
      L.refreshFilterDropdowns(editGenderSelect.value, editTypeSelect.value, editCountrySelect, editDivisionSelect, false);
    });
    editTypeSelect.addEventListener("change", function () {
      L.refreshFilterDropdowns(editGenderSelect.value, editTypeSelect.value, editCountrySelect, editDivisionSelect, false);
    });
    editCountrySelect.addEventListener("change", function () {
      L.refreshFilterDropdowns(editGenderSelect.value, editTypeSelect.value, editCountrySelect, editDivisionSelect, true);
    });
  }

  if (editConfigForm) {
    editConfigForm.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (state.isBusy) return;
      state.isBusy = true;
      try {
        const res = await L.apiPost("/api/leagues/" + leagueId + "/config/", {
          name: document.getElementById("edit-league-name").value,
          number_of_teams: document.getElementById("edit-team-count").value,
          format: document.getElementById("edit-format").value,
          gender: editGenderSelect.value,
          team_type: editTypeSelect.value,
          min_strength: editMinSelect.value,
          max_strength: editMaxSelect.value,
          country: editCountrySelect.value,
          division: editDivisionSelect && !editDivisionSelect.disabled ? editDivisionSelect.value : "",
        });
        if (!res.ok || !res.data.success) {
          showFeedback(res.data.error_message || "Could not update configuration.", true);
        } else {
          window.location.reload();
        }
      } finally {
        state.isBusy = false;
      }
    });
  }

  renderSelectedRoster();
})();
