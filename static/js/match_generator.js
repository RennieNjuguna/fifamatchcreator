(function () {
  const form = document.getElementById("generator-form");
  if (!form) return;

  const genderButtons = Array.from(document.querySelectorAll("[data-gender-option]"));
  const teamTypeButtons = Array.from(document.querySelectorAll("[data-team-type-option]"));
  const minPicker = document.getElementById("min-strength-picker");
  const maxPicker = document.getElementById("max-strength-picker");
  const minReadout = document.getElementById("min-strength-readout");
  const maxReadout = document.getElementById("max-strength-readout");
  const countrySelect = document.getElementById("country-select");
  const divisionSelect = document.getElementById("division-select");
  const countInput = document.getElementById("match-count-input");
  const countDecBtn = document.getElementById("count-dec-btn");
  const countIncBtn = document.getElementById("count-inc-btn");
  const excludeToggle = document.getElementById("exclude-previous-toggle");
  const exclusionStatusText = document.getElementById("exclusion-status-text");
  const inlineResetBtn = document.getElementById("inline-reset-exclusions-btn");
  const generateBtn = document.getElementById("generate-match-btn");
  const shuffleBtn = document.getElementById("shuffle-match-btn");
  const errorEl = document.getElementById("generator-error");
  const infoEl = document.getElementById("generator-info");
  const matchDisplayArea = document.getElementById("match-display-area");
  const lockedHomeInput = document.getElementById("locked-home-team-id");
  const historySummaryText = document.getElementById("history-summary-text");
  const batchIndicatorPill = document.getElementById("batch-indicator-pill");
  const navHistoryBadge = document.getElementById("nav-history-badge");
  const mobileNavHistoryBadge = document.getElementById("mobile-nav-history-badge");

  const STAR_PATH =
    "M10 1l2.39 4.84 5.34.78-3.86 3.76.91 5.32L10 13.27l-4.78 2.51.91-5.32L2.27 6.62l5.34-.78z";
  const initialLockedHtml = lockedHomeInput && lockedHomeInput.value ? matchDisplayArea.innerHTML : null;

  let state = {
    gender: getActiveOption(genderButtons, "data-gender-option", "men"),
    teamType: getActiveOption(teamTypeButtons, "data-team-type-option", "all"),
    minStrength: parseFloat(minPicker ? minPicker.dataset.value : "0.5") || 0.5,
    maxStrength: parseFloat(maxPicker ? maxPicker.dataset.value : "5.0") || 5.0,
    isBusy: false,
  };

  function getActiveOption(buttons, attr, fallback) {
    const active = buttons.find((btn) => btn.getAttribute("aria-checked") === "true");
    return active ? active.getAttribute(attr) : fallback;
  }

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.startsWith(name + "=")) {
        return decodeURIComponent(cookie.substring(name.length + 1));
      }
    }
    return "";
  }

  function getCsrfToken() {
    const cookieToken = getCookie("csrftoken");
    if (cookieToken) return cookieToken;
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function escapeHtml(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatStrength(val) {
    return Number(val).toFixed(1);
  }

  function setPillActive(buttons, attr, selectedValue) {
    buttons.forEach((btn) => {
      const isSelected = btn.getAttribute(attr) === selectedValue;
      btn.setAttribute("aria-checked", String(isSelected));
      if (isSelected) {
        btn.classList.add("pill-active-gold", "font-semibold");
        btn.classList.remove("text-slate-300", "text-zinc-300", "hover:text-white");
      } else {
        btn.classList.remove("pill-active-gold", "font-semibold");
        btn.classList.add("text-slate-300", "hover:text-white");
      }
    });
  }

  function createStarSvg(fillState, uid, sizeClass, hoverPreview) {
    const filledColor = hoverPreview ? "#60a5fa" : "#edb607";
    const emptyColor = "rgba(255,255,255,0.15)";
    if (fillState === "half") {
      const gradId = "grad-" + uid;
      return (
        '<svg viewBox="0 0 20 20" class="' + sizeClass + ' pointer-events-none" fill="none" aria-hidden="true">' +
        "<defs>" +
        '<linearGradient id="' + gradId + '">' +
        '<stop offset="50%" stop-color="' + filledColor + '"></stop>' +
        '<stop offset="50%" stop-color="' + emptyColor + '"></stop>' +
        "</linearGradient>" +
        "</defs>" +
        '<path fill="url(#' + gradId + ')" d="' + STAR_PATH + '"></path>' +
        "</svg>"
      );
    }
    const color = fillState === "full" ? filledColor : emptyColor;
    return (
      '<svg viewBox="0 0 20 20" class="' + sizeClass + ' pointer-events-none" fill="none" aria-hidden="true">' +
      '<path fill="' + color + '" d="' + STAR_PATH + '"></path>' +
      "</svg>"
    );
  }

  function getStarStates(val) {
    const states = [];
    for (let i = 1; i <= 5; i += 1) {
      if (val >= i) states.push("full");
      else if (val >= i - 0.5) states.push("half");
      else states.push("empty");
    }
    return states;
  }

  function renderStarPicker(container, currentValue, previewValue, prefix) {
    if (!container) return;
    const displayVal = previewValue !== null ? previewValue : currentValue;
    const isPreview = previewValue !== null;
    const states = getStarStates(displayVal);
    let html = "";

    for (let i = 1; i <= 5; i += 1) {
      const leftVal = (i - 0.5).toFixed(1);
      const rightVal = i.toFixed(1);
      html +=
        '<div class="relative inline-block w-5 h-5 lg:w-6 lg:h-6 xl:w-7 xl:h-7">' +
        createStarSvg(states[i - 1], prefix + "-" + i, "w-5 h-5 lg:w-6 lg:h-6 xl:w-7 xl:h-7", isPreview) +
        '<button type="button" role="radio" data-star-val="' + leftVal + '" aria-label="' + leftVal + ' stars" aria-checked="' + (Number(currentValue).toFixed(1) === leftVal) + '" class="absolute inset-y-0 left-0 w-1/2 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-l"></button>' +
        '<button type="button" role="radio" data-star-val="' + rightVal + '" aria-label="' + rightVal + ' stars" aria-checked="' + (Number(currentValue).toFixed(1) === rightVal) + '" class="absolute inset-y-0 right-0 w-1/2 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-r"></button>' +
        "</div>";
    }
    container.innerHTML = html;
  }

  function attachPickerEvents(container, kind) {
    if (!container) return;
    const prefix = "picker-" + kind;

    function getValue() {
      return kind === "min" ? state.minStrength : state.maxStrength;
    }

    function updateReadouts() {
      if (minReadout) minReadout.textContent = formatStrength(state.minStrength);
      if (maxReadout) maxReadout.textContent = formatStrength(state.maxStrength);
      renderStarPicker(minPicker, state.minStrength, null, "picker-min");
      renderStarPicker(maxPicker, state.maxStrength, null, "picker-max");
    }

    container.addEventListener("mousemove", function (event) {
      const btn = event.target.closest("[data-star-val]");
      if (!btn) return;
      const hoverVal = parseFloat(btn.getAttribute("data-star-val"));
      if (Number(container.dataset.hoverVal || -1) === hoverVal) return;
      container.dataset.hoverVal = String(hoverVal);
      const svgs = container.querySelectorAll("svg");
      const states = getStarStates(hoverVal);
      svgs.forEach((svg, idx) => {
        const path = svg.querySelector("path");
        const defs = svg.querySelector("defs");
        if (defs) defs.remove();
        if (!path) return;
        const st = states[idx];
        if (st === "full") {
          path.setAttribute("fill", "#60a5fa");
        } else if (st === "empty") {
          path.setAttribute("fill", "rgba(255,255,255,0.15)");
        } else {
          const gId = "hover-" + prefix + "-" + idx;
          const ns = "http://www.w3.org/2000/svg";
          const newDefs = document.createElementNS(ns, "defs");
          const grad = document.createElementNS(ns, "linearGradient");
          grad.setAttribute("id", gId);
          const s1 = document.createElementNS(ns, "stop");
          s1.setAttribute("offset", "50%");
          s1.setAttribute("stop-color", "#60a5fa");
          const s2 = document.createElementNS(ns, "stop");
          s2.setAttribute("offset", "50%");
          s2.setAttribute("stop-color", "rgba(255,255,255,0.15)");
          grad.appendChild(s1);
          grad.appendChild(s2);
          newDefs.appendChild(grad);
          svg.insertBefore(newDefs, path);
          path.setAttribute("fill", "url(#" + gId + ")");
        }
      });
    });

    container.addEventListener("mouseleave", function () {
      delete container.dataset.hoverVal;
      renderStarPicker(container, getValue(), null, prefix);
    });

    container.addEventListener("click", function (event) {
      const btn = event.target.closest("[data-star-val]");
      if (!btn) return;
      const val = parseFloat(btn.getAttribute("data-star-val"));
      if (kind === "min") {
        state.minStrength = val;
        if (state.maxStrength < val) state.maxStrength = val;
      } else {
        state.maxStrength = val;
        if (state.minStrength > val) state.minStrength = val;
      }
      delete container.dataset.hoverVal;
      updateReadouts();
      persistPreferences();
    });
  }

  async function refreshFilterDropdowns(preserveCountry) {
    const selectedCountry = preserveCountry ? countrySelect.value : "";
    const qs = new URLSearchParams({
      gender: state.gender,
      team_type: state.teamType,
      country: selectedCountry,
    });

    try {
      const resp = await fetch("/api/filters/?" + qs.toString(), {
        credentials: "same-origin",
      });
      if (!resp.ok) return;
      const data = await resp.json();

      const countries = data.countries || [];
      let countryHtml = '<option value="" class="bg-zinc-900">All countries</option>';
      countries.forEach((c) => {
        const selected = c === selectedCountry ? " selected" : "";
        countryHtml += '<option value="' + escapeHtml(c) + '" class="bg-zinc-900"' + selected + ">" + escapeHtml(c) + "</option>";
      });
      countrySelect.innerHTML = countryHtml;

      const divisions = data.divisions || [];
      let divHtml = '<option value="" class="bg-zinc-900">All divisions</option>';
      divisions.forEach((d) => {
        const selected = data.auto_division && d === data.auto_division ? " selected" : "";
        divHtml += '<option value="' + escapeHtml(d) + '" class="bg-zinc-900"' + selected + ">" + escapeHtml(d) + "</option>";
      });
      divisionSelect.innerHTML = divHtml;
      divisionSelect.disabled = Boolean(data.division_disabled);
    } catch (_) {
      // Fail gracefully without breaking current UI state
    }
  }

  function isExcludeEnabled() {
    return excludeToggle ? excludeToggle.checked : false;
  }

  async function persistPreferences() {
    const excludeEnabled = isExcludeEnabled();
    try {
      const resp = await fetch("/api/preferences/", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({
          exclude_previous: excludeEnabled,
          exclude_played_teams: excludeEnabled,
          gender: state.gender,
          team_type: state.teamType,
          min_strength: formatStrength(state.minStrength),
          max_strength: formatStrength(state.maxStrength),
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        updateCounters(data);
      }
    } catch (_) {
      // Ignore network hiccup on background preference sync
    }
  }

  function updateCounters(data) {
    const exclPairings =
      typeof data.excluded_total_count === "number"
        ? data.excluded_total_count
        : data.excluded_pairings_count;
    const exclTeams =
      typeof data.excluded_teams_count === "number" ? data.excluded_teams_count : 0;

    if (exclusionStatusText && typeof exclPairings === "number") {
      exclusionStatusText.textContent =
        exclPairings + " pairings · " + exclTeams + " teams excluded";
    }

    const histTotal =
      typeof data.history_total_count === "number"
        ? data.history_total_count
        : data.total_matches;
    const histCurr =
      typeof data.current_session_history_count === "number"
        ? data.current_session_history_count
        : data.current_session_matches;
    const histPrev =
      typeof data.previous_session_history_count === "number"
        ? data.previous_session_history_count
        : data.previous_session_matches;

    if (inlineResetBtn && typeof exclPairings === "number") {
      const hasAny = exclPairings > 0 || exclTeams > 0 || (typeof histTotal === "number" && histTotal > 0);
      inlineResetBtn.classList.toggle("hidden", !hasAny);
    }

    if (historySummaryText && typeof histTotal === "number") {
      historySummaryText.innerHTML =
        'History: <strong class="text-white">' +
        histTotal +
        '</strong> match(es) <span class="text-slate-400">(' +
        histCurr +
        " current session · " +
        histPrev +
        " prior)</span>";
    }

    if (navHistoryBadge && typeof histTotal === "number") {
      navHistoryBadge.textContent = String(histTotal);
      navHistoryBadge.classList.toggle("hidden", histTotal === 0);
    }
    if (mobileNavHistoryBadge && typeof histTotal === "number") {
      mobileNavHistoryBadge.textContent = String(histTotal);
      mobileNavHistoryBadge.classList.toggle("hidden", histTotal === 0);
    }
    if (batchIndicatorPill && histTotal === 0) {
      batchIndicatorPill.classList.add("hidden");
    }
  }

  function renderTeamCard(sideLabel, team, uidPrefix) {
    const isMen = team.gender === "men";
    const glowClass = isMen ? "team-card-men" : "team-card-women";
    const genderBadgeClass = isMen
      ? "text-cyan-200 bg-cyan-500/10 border-cyan-400/35"
      : "text-pink-200 bg-pink-500/10 border-pink-400/35";

    const crestHtml = team.logo
      ? '<img src="' +
        escapeHtml(team.logo) +
        '" alt="' +
        escapeHtml(team.name) +
        '" class="w-14 h-14 sm:w-16 sm:h-16 lg:w-24 lg:h-24 object-contain drop-shadow-[0_6px_14px_rgba(0,0,0,0.45)]" onerror="this.classList.add(\'hidden\'); this.nextElementSibling.classList.remove(\'hidden\');">' +
        '<div class="hidden w-14 h-14 sm:w-16 sm:h-16 lg:w-24 lg:h-24 rounded-full bg-gradient-to-br from-[#082254] to-[#020b1f] border border-cyan-400/30 flex items-center justify-center text-white text-sm sm:text-xl font-bold tracking-tight">' +
        escapeHtml(team.initials) +
        "</div>"
      : '<div class="w-14 h-14 sm:w-16 sm:h-16 lg:w-24 lg:h-24 rounded-full bg-gradient-to-br from-[#082254] to-[#020b1f] border border-cyan-400/30 flex items-center justify-center text-white text-sm sm:text-xl font-bold tracking-tight">' +
        escapeHtml(team.initials) +
        "</div>";

    const stars = (team.stars || getStarStates(parseFloat(team.strength))).map((st, idx) =>
      createStarSvg(st, uidPrefix + "-" + idx, "w-4 h-4 sm:w-5 sm:h-5 lg:w-7 lg:h-7", false)
    );

    return (
      '<div class="hud-card flex-1 min-w-0 flex flex-col items-center gap-2 sm:gap-3.5 rounded-2xl border p-3 sm:p-4 lg:p-6 transition-all ' +
      glowClass +
      '">' +
      '<span class="text-xs font-mono font-semibold uppercase tracking-[0.2em] text-slate-300">' +
      escapeHtml(sideLabel) +
      "</span>" +
      '<div class="flex flex-col items-center gap-2 sm:gap-3.5 w-full animate-reveal">' +
      crestHtml +
      '<div class="flex flex-wrap items-center justify-center gap-1.5">' +
      '<span class="text-[10px] font-semibold uppercase tracking-wide rounded-full px-2 py-0.5 border ' +
      genderBadgeClass +
      '">' +
      escapeHtml(team.gender_label) +
      "</span>" +
      '<span class="text-[10px] font-semibold uppercase tracking-wide rounded-full px-2 py-0.5 border border-white/15 bg-white/5 text-slate-300">' +
      escapeHtml(team.category_label) +
      "</span>" +
      "</div>" +
      '<div class="text-center w-full">' +
      '<p class="text-xs sm:text-lg font-bold text-white line-clamp-2 h-8 sm:h-14">' +
      escapeHtml(team.name) +
      "</p>" +
      '<p class="text-xs sm:text-sm text-slate-300 mt-0.5 sm:mt-1 truncate h-4 sm:h-5">' +
      escapeHtml(team.country) +
      "</p>" +
      '<p class="text-xs sm:text-sm text-slate-400 truncate h-4 sm:h-5">' +
      escapeHtml(team.division) +
      "</p>" +
      "</div>" +
      '<div class="mt-2"><div class="flex items-center gap-0.5" title="' +
      escapeHtml(team.strength) +
      ' / 5.0 stars" aria-label="' +
      escapeHtml(team.strength) +
      ' out of 5 stars">' +
      stars.join("") +
      '<span class="ml-1.5 text-xs font-mono font-semibold text-cyan-200 tabular-nums">' +
      escapeHtml(team.strength) +
      "</span>" +
      "</div></div>" +
      "</div>" +
      "</div>"
    );
  }

  function renderPlaceholderCard(sideLabel) {
    let emptyStars = "";
    for (let i = 0; i < 5; i += 1) {
      emptyStars += createStarSvg("empty", "ph-" + sideLabel + "-" + i, "w-4 h-4 sm:w-5 sm:h-5 lg:w-7 lg:h-7", false);
    }
    return (
      '<div class="hud-card flex-1 min-w-0 flex flex-col items-center gap-2 sm:gap-3.5 rounded-2xl border p-3 sm:p-4 lg:p-6 transition-all">' +
      '<span class="text-xs font-mono font-semibold uppercase tracking-[0.2em] text-slate-400">' +
      escapeHtml(sideLabel) +
      "</span>" +
      '<div class="flex flex-col items-center gap-2 sm:gap-3.5 w-full">' +
      '<div class="w-14 h-14 sm:w-16 sm:h-16 lg:w-24 lg:h-24 rounded-full bg-gradient-to-br from-[#082254] to-[#020b1f] border border-cyan-400/25 shadow-[0_0_24px_rgba(34,211,238,0.12)] flex items-center justify-center text-cyan-200 text-xl sm:text-3xl font-bold">?</div>' +
      '<div class="text-center w-full">' +
      '<p class="text-xs sm:text-lg font-bold text-white line-clamp-2 h-8 sm:h-14">---</p>' +
      '<p class="text-xs sm:text-sm text-slate-400 mt-0.5 sm:mt-1 truncate h-4 sm:h-5">—</p>' +
      '<p class="text-xs sm:text-sm text-slate-500 truncate h-4 sm:h-5">—</p>' +
      "</div>" +
      '<div class="mt-2"><div class="flex items-center gap-0.5" aria-hidden="true">' +
      emptyStars +
      "</div></div>" +
      "</div>" +
      "</div>"
    );
  }

  function renderVsBadge() {
    return (
      '<div class="flex items-center justify-center px-0.5 sm:px-1">' +
      '<div class="w-8 h-8 sm:w-9 sm:h-9 lg:w-11 lg:h-11 rounded-full border border-cyan-400/25 bg-slate-950/90 backdrop-blur-md shadow-[0_0_18px_rgba(34,211,238,0.16)] flex items-center justify-center text-[10px] sm:text-xs lg:text-sm font-mono font-bold uppercase tracking-wider text-cyan-200">vs</div>' +
      "</div>"
    );
  }

  function resetArenaToPlaceholder() {
    if (initialLockedHtml) {
      matchDisplayArea.innerHTML = initialLockedHtml;
      return;
    }
    matchDisplayArea.innerHTML =
      '<div class="flex items-stretch gap-2 sm:gap-4">' +
      renderPlaceholderCard("Home") +
      renderVsBadge() +
      renderPlaceholderCard("Away") +
      "</div>";
  }

  function renderGeneratedMatches(matches, batchCode) {
    if (!matches || matches.length === 0) {
      resetArenaToPlaceholder();
      return;
    }

    if (matches.length === 1) {
      const m = matches[0];
      matchDisplayArea.innerHTML =
        '<div class="flex items-stretch gap-2 sm:gap-4">' +
        renderTeamCard("Home", m.home, "m0-h-" + batchCode) +
        renderVsBadge() +
        renderTeamCard("Away", m.away, "m0-a-" + batchCode) +
        "</div>";
      return;
    }

    const rowsHtml = matches
      .map(function (m, idx) {
        return (
          '<div class="space-y-2">' +
          '<div class="flex items-center justify-between text-xs text-slate-300 px-1">' +
          '<span class="font-mono font-semibold uppercase tracking-wider text-cyan-200/90">Match ' + (idx + 1) + " of " + matches.length + "</span>" +
          '<span class="text-slate-400">' + escapeHtml(m.category_label) + "</span>" +
          "</div>" +
          '<div class="flex items-stretch gap-2 sm:gap-4">' +
          renderTeamCard("Home", m.home, "m" + idx + "-h-" + batchCode) +
          renderVsBadge() +
          renderTeamCard("Away", m.away, "m" + idx + "-a-" + batchCode) +
          "</div>" +
          "</div>"
        );
      })
      .join("");

    matchDisplayArea.innerHTML = '<div class="space-y-6">' + rowsHtml + "</div>";
  }

  function setBusy(busy, actionMode) {
    state.isBusy = busy;
    generateBtn.disabled = busy;
    if (shuffleBtn) shuffleBtn.disabled = busy;
    if (busy) {
      generateBtn.textContent = actionMode === "shuffle" ? "Shuffling..." : "Generating...";
    } else {
      const cnt = getMatchCount();
      generateBtn.textContent = cnt > 1 ? "Generate Matches" : "Generate Match";
    }
  }

  function getMatchCount() {
    if (!countInput) return 1;
    let val = parseInt(countInput.value, 10);
    if (isNaN(val) || val < 1) val = 1;
    if (val > 20) val = 20;
    countInput.value = String(val);
    return val;
  }

  async function runGeneration(actionMode) {
    if (state.isBusy) return;
    errorEl.classList.add("hidden");
    infoEl.classList.add("hidden");
    setBusy(true, actionMode);

    const excludeEnabled = isExcludeEnabled();
    const payload = {
      gender: state.gender,
      team_type: state.teamType,
      min_strength: formatStrength(state.minStrength),
      max_strength: formatStrength(state.maxStrength),
      country: countrySelect ? countrySelect.value : "",
      division: divisionSelect && !divisionSelect.disabled ? divisionSelect.value : divisionSelect ? divisionSelect.value : "",
      count: getMatchCount(),
      exclude_previous: excludeEnabled,
      exclude_played_teams: excludeEnabled,
      locked_home_team_id: lockedHomeInput && lockedHomeInput.value ? lockedHomeInput.value : null,
      action_mode: actionMode,
    };

    try {
      const resp = await fetch("/api/generate/", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      updateCounters(data);

      if (!data.success) {
        errorEl.textContent = data.error_message || "Could not generate a match with these filters.";
        errorEl.classList.remove("hidden");
        resetArenaToPlaceholder();
        if (batchIndicatorPill) batchIndicatorPill.classList.add("hidden");
      } else {
        renderGeneratedMatches(data.matches, data.batch_code);
        if (shuffleBtn) shuffleBtn.classList.remove("hidden");
        if (batchIndicatorPill && data.batch_code) {
          batchIndicatorPill.textContent = "Batch #" + data.batch_code;
          batchIndicatorPill.classList.remove("hidden");
        }
        if (data.info_message) {
          infoEl.textContent = data.info_message;
          infoEl.classList.remove("hidden");
        }
        if (window.innerWidth < 768 && matchDisplayArea) {
          const rect = matchDisplayArea.getBoundingClientRect();
          if (rect.top < 64) {
            matchDisplayArea.scrollIntoView({ behavior: "smooth", block: "start" });
          }
        }
      }
    } catch (_) {
      errorEl.textContent = "A network error occurred while generating matches. Please try again.";
      errorEl.classList.remove("hidden");
    } finally {
      setBusy(false, actionMode);
    }
  }

  // Event bindings
  genderButtons.forEach((btn) => {
    btn.addEventListener("click", function () {
      const nextGender = btn.getAttribute("data-gender-option");
      if (nextGender === state.gender) return;
      state.gender = nextGender;
      setPillActive(genderButtons, "data-gender-option", nextGender);
      refreshFilterDropdowns(false);
      persistPreferences();
    });
  });

  teamTypeButtons.forEach((btn) => {
    btn.addEventListener("click", function () {
      const nextType = btn.getAttribute("data-team-type-option");
      if (nextType === state.teamType) return;
      state.teamType = nextType;
      setPillActive(teamTypeButtons, "data-team-type-option", nextType);
      refreshFilterDropdowns(false);
      persistPreferences();
    });
  });

  if (countrySelect) {
    countrySelect.addEventListener("change", function () {
      refreshFilterDropdowns(true);
    });
  }

  if (countDecBtn && countInput) {
    countDecBtn.addEventListener("click", function () {
      const next = Math.max(1, getMatchCount() - 1);
      countInput.value = String(next);
      setBusy(false, "generate");
    });
  }

  if (countIncBtn && countInput) {
    countIncBtn.addEventListener("click", function () {
      const next = Math.min(20, getMatchCount() + 1);
      countInput.value = String(next);
      setBusy(false, "generate");
    });
  }

  if (countInput) {
    countInput.addEventListener("change", function () {
      getMatchCount();
      setBusy(false, "generate");
    });
  }

  if (excludeToggle) {
    excludeToggle.addEventListener("change", function () {
      persistPreferences();
    });
  }

  if (inlineResetBtn) {
    inlineResetBtn.addEventListener("click", async function () {
      try {
        const resp = await fetch("/api/history/reset/", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": getCsrfToken() },
        });
        if (resp.ok) {
          const data = await resp.json();
          updateCounters(data);
          errorEl.classList.add("hidden");
          infoEl.textContent = "Match history cleared and exclusion list reset. All teams and matchups can be drawn again.";
          infoEl.classList.remove("hidden");
        }
      } catch (_) {
        // Ignore network errors
      }
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    runGeneration("generate");
  });

  if (shuffleBtn) {
    shuffleBtn.addEventListener("click", function () {
      runGeneration("shuffle");
    });
  }

  // Initialize star pickers
  renderStarPicker(minPicker, state.minStrength, null, "picker-min");
  renderStarPicker(maxPicker, state.maxStrength, null, "picker-max");
  if (minReadout) minReadout.textContent = formatStrength(state.minStrength);
  if (maxReadout) maxReadout.textContent = formatStrength(state.maxStrength);
  attachPickerEvents(minPicker, "min");
  attachPickerEvents(maxPicker, "max");
})();
