(function () {
  const form = document.getElementById("league-create-form");
  if (!form || !window.FMCLeague) return;

  const L = window.FMCLeague;
  const nameInput = document.getElementById("league-name-input");
  const countInput = document.getElementById("league-team-count-input");
  const countDec = document.getElementById("league-count-dec");
  const countInc = document.getElementById("league-count-inc");
  const presetBtns = Array.from(document.querySelectorAll("[data-team-preset]"));
  const formatBtns = Array.from(document.querySelectorAll("[data-league-format]"));
  const genderBtns = Array.from(document.querySelectorAll("[data-league-gender]"));
  const typeBtns = Array.from(document.querySelectorAll("[data-league-team-type]"));
  const countrySelect = document.getElementById("league-country-select");
  const divisionSelect = document.getElementById("league-division-select");
  const winPtsInput = document.getElementById("league-win-pts");
  const drawPtsInput = document.getElementById("league-draw-pts");
  const lossPtsInput = document.getElementById("league-loss-pts");
  const tieBreakerSelect = document.getElementById("league-tie-breaker");
  const isPublicCheckbox = document.getElementById("league-is-public");
  const formatPreview = document.getElementById("format-fixture-preview");
  const eligibleBadge = document.getElementById("eligible-count-badge");
  const poolWarning = document.getElementById("eligible-pool-warning");
  const previewGrid = document.getElementById("eligible-preview-grid");
  const submitBtn = document.getElementById("create-league-submit-btn");
  const errorEl = document.getElementById("league-create-error");

  const state = {
    format: "single_round_robin",
    gender: "men",
    teamType: "club",
    minStrength: "0.5",
    maxStrength: "5.0",
    eligibleCount: 0,
    isBusy: false,
  };

  function getTeamCount() {
    let val = parseInt(countInput.value, 10);
    if (isNaN(val) || val < 2) val = 2;
    if (val > 40) val = 40;
    countInput.value = String(val);
    return val;
  }

  function updateFixturePreview() {
    const n = getTeamCount();
    const isDouble = state.format === "double_round_robin";
    const srrRounds = n % 2 === 0 ? n - 1 : n;
    const totalRounds = isDouble ? srrRounds * 2 : srrRounds;
    const totalFixtures = isDouble ? n * (n - 1) : (n * (n - 1)) / 2;
    const matchesPerTeam = isDouble ? (n - 1) * 2 : n - 1;
    const byeNote = n % 2 === 1 ? " · includes bye rounds" : "";
    if (formatPreview) {
      formatPreview.textContent =
        n +
        " teams · " +
        totalRounds +
        " rounds · " +
        totalFixtures +
        " fixtures (" +
        matchesPerTeam +
        " matches per team" +
        byeNote +
        ")";
    }
    updateEligibilityWarning();
  }

  function updateEligibilityWarning() {
    if (!poolWarning) return;
    const n = getTeamCount();
    if (state.eligibleCount < n) {
      poolWarning.textContent =
        "Only " +
        state.eligibleCount +
        " eligible team(s) match your current filters, which is fewer than " +
        n +
        " teams. You can broaden your filters for Random Selection or pick across all " +
        state.teamType +
        " teams in Stage 2 Manual Selection.";
      poolWarning.classList.remove("hidden");
    } else {
      poolWarning.classList.add("hidden");
    }
  }

  async function refreshEligiblePreview() {
    const qs = new URLSearchParams({
      gender: state.gender,
      team_type: state.teamType,
      min_strength: state.minStrength,
      max_strength: state.maxStrength,
      country: countrySelect ? countrySelect.value : "",
      division: divisionSelect && !divisionSelect.disabled ? divisionSelect.value : divisionSelect ? divisionSelect.value : "",
      limit: "24",
    });

    try {
      const resp = await fetch("/api/leagues/eligible-teams/?" + qs.toString(), {
        credentials: "same-origin",
      });
      if (!resp.ok) return;
      const data = await resp.json();
      state.eligibleCount = data.total_count || 0;
      if (eligibleBadge) {
        eligibleBadge.textContent = state.eligibleCount + " eligible teams";
      }
      updateEligibilityWarning();

      if (previewGrid) {
        const teams = data.teams || [];
        if (teams.length === 0) {
          previewGrid.innerHTML =
            '<div class="col-span-full rounded-xl border border-white/10 bg-slate-950/60 p-6 text-center text-xs text-slate-400">No teams match these exact filters.</div>';
          return;
        }
        previewGrid.innerHTML = teams
          .map(function (t, idx) {
            return (
              '<div class="flex items-center gap-3 rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5">' +
              L.renderTeamCrest(t, "w-9 h-9") +
              '<div class="min-w-0 flex-1">' +
              '<p class="text-xs font-semibold text-white truncate">' +
              L.escapeHtml(t.name) +
              "</p>" +
              '<p class="text-[11px] text-slate-400 truncate">' +
              L.escapeHtml(t.country) +
              " · " +
              L.escapeHtml(t.division) +
              "</p>" +
              '<div class="mt-0.5">' +
              L.renderStarRating(t.strength, "prev-" + idx, "w-3 h-3") +
              "</div>" +
              "</div>" +
              "</div>"
            );
          })
          .join("");
      }
    } catch (_) {
      // Ignore transient preview error
    }
  }

  L.initStarRangePickers({
    minPicker: document.getElementById("league-min-picker"),
    maxPicker: document.getElementById("league-max-picker"),
    minReadout: document.getElementById("league-min-readout"),
    maxReadout: document.getElementById("league-max-readout"),
    initialMin: "0.5",
    initialMax: "5.0",
    onChange: function (minVal, maxVal) {
      state.minStrength = minVal;
      state.maxStrength = maxVal;
      refreshEligiblePreview();
    },
  });

  formatBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.format = btn.getAttribute("data-league-format");
      L.setPillActive(formatBtns, "data-league-format", state.format);
      updateFixturePreview();
    });
  });

  genderBtns.forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const next = btn.getAttribute("data-league-gender");
      if (next === state.gender) return;
      state.gender = next;
      L.setPillActive(genderBtns, "data-league-gender", next);
      await L.refreshFilterDropdowns(state.gender, state.teamType, countrySelect, divisionSelect, false);
      refreshEligiblePreview();
    });
  });

  typeBtns.forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const next = btn.getAttribute("data-league-team-type");
      if (next === state.teamType) return;
      state.teamType = next;
      L.setPillActive(typeBtns, "data-league-team-type", next);
      await L.refreshFilterDropdowns(state.gender, state.teamType, countrySelect, divisionSelect, false);
      refreshEligiblePreview();
    });
  });

  if (countrySelect) {
    countrySelect.addEventListener("change", async function () {
      await L.refreshFilterDropdowns(state.gender, state.teamType, countrySelect, divisionSelect, true);
      refreshEligiblePreview();
    });
  }

  if (divisionSelect) {
    divisionSelect.addEventListener("change", refreshEligiblePreview);
  }

  if (countDec) {
    countDec.addEventListener("click", function () {
      countInput.value = String(Math.max(2, getTeamCount() - 1));
      updateFixturePreview();
    });
  }

  if (countInc) {
    countInc.addEventListener("click", function () {
      countInput.value = String(Math.min(40, getTeamCount() + 1));
      updateFixturePreview();
    });
  }

  if (countInput) {
    countInput.addEventListener("change", updateFixturePreview);
    countInput.addEventListener("input", function () {
      const raw = parseInt(countInput.value, 10);
      if (!isNaN(raw) && raw >= 2 && raw <= 40) {
        updateFixturePreview();
      }
    });
  }

  presetBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      countInput.value = btn.getAttribute("data-team-preset");
      updateFixturePreview();
    });
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (state.isBusy) return;
    errorEl.classList.add("hidden");

    const name = (nameInput.value || "").trim();
    if (!name) {
      errorEl.textContent = "Please enter a League Name.";
      errorEl.classList.remove("hidden");
      nameInput.focus();
      return;
    }

    state.isBusy = true;
    submitBtn.disabled = true;
    submitBtn.textContent = "Creating League...";

    try {
      const res = await L.apiPost("/api/leagues/create/", {
        name: name,
        number_of_teams: getTeamCount(),
        format: state.format,
        gender: state.gender,
        team_type: state.teamType,
        min_strength: state.minStrength,
        max_strength: state.maxStrength,
        country: countrySelect ? countrySelect.value : "",
        division: divisionSelect ? divisionSelect.value : "",
        win_points: winPtsInput ? winPtsInput.value : 3,
        draw_points: drawPtsInput ? drawPtsInput.value : 1,
        loss_points: lossPtsInput ? lossPtsInput.value : 0,
        tie_breaker: tieBreakerSelect ? tieBreakerSelect.value : "head_to_head",
        is_public: isPublicCheckbox ? isPublicCheckbox.checked : true,
      });
      if (!res.ok || !res.data.success) {
        errorEl.textContent = res.data.error_message || "Could not create league.";
        errorEl.classList.remove("hidden");
        submitBtn.disabled = false;
        submitBtn.textContent = "Continue to Team Selection →";
        state.isBusy = false;
        return;
      }
      window.location.href = res.data.redirect_url;
    } catch (_) {
      errorEl.textContent = "Network error while creating league. Please try again.";
      errorEl.classList.remove("hidden");
      submitBtn.disabled = false;
      submitBtn.textContent = "Continue to Team Selection →";
      state.isBusy = false;
    }
  });

  updateFixturePreview();
  refreshEligiblePreview();
})();
