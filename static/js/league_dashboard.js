(function () {
  const root = document.getElementById("league-dashboard-root");
  if (!root || !window.FMCLeague) return;

  const L = window.FMCLeague;
  const leagueId = root.getAttribute("data-league-id");
  const canManageBase = root.getAttribute("data-can-manage") === "true";
  const shareUrl = root.getAttribute("data-share-url") || window.location.href;

  let dashboard = null;
  try {
    const raw = document.getElementById("initial-dashboard-data");
    dashboard = raw ? JSON.parse(raw.textContent || "{}") : null;
  } catch (_) {
    dashboard = null;
  }
  if (!dashboard || !dashboard.league) return;

  const state = {
    statusFilter: "all",
    roundFilter: "all",
    selectedTeamId: dashboard.selected_team_id,
    isBusy: false,
  };

  const feedbackEl = document.getElementById("dashboard-feedback");
  const statusBadgeEl = document.getElementById("dashboard-status-badge");
  const finaleSection = document.getElementById("sec-finale");
  const jumpFinaleLink = document.getElementById("jump-finale-link");
  const confettiCanvas = document.getElementById("celebration-confetti-canvas");
  const standingsTbody = document.getElementById("standings-tbody");
  const statsContainer = document.getElementById("league-statistics-cards");
  const roundsContainer = document.getElementById("fixtures-rounds-container");
  const teamSelect = document.getElementById("team-performance-select");
  const teamPerfBody = document.getElementById("team-performance-body");
  const roundFilterSelect = document.getElementById("fixture-round-filter");
  const filterBtns = Array.from(document.querySelectorAll("[data-fixture-status-filter]"));

  const copyShareBtn = document.getElementById("copy-share-link-btn");
  const archiveBtn = document.getElementById("dashboard-archive-btn");
  const unarchiveBtn = document.getElementById("dashboard-unarchive-btn");
  const deleteBtn = document.getElementById("dashboard-delete-btn");

  function canEditNow() {
    return canManageBase && dashboard.league.status !== "archived";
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

  function renderOverview() {
    const stats = dashboard.statistics;
    const lg = dashboard.league;
    const setText = function (id, val) {
      const el = document.getElementById(id);
      if (el) el.textContent = String(val);
    };
    setText("kpi-teams-count", (dashboard.participants || []).length);
    setText("kpi-total-fixtures", stats.total_fixtures);
    setText("kpi-completed-matches", stats.completed_matches);
    setText("kpi-remaining-matches", stats.remaining_matches);
    setText("kpi-completion-pct", stats.completion_percentage + "%");
    setText("kpi-total-goals", stats.total_goals);
    setText("overview-completion-label", stats.completion_percentage + "% Completed");

    const bar = document.getElementById("overview-progress-bar");
    if (bar) bar.style.width = stats.completion_percentage + "%";

    if (statusBadgeEl) {
      statusBadgeEl.textContent = lg.status_label;
      statusBadgeEl.className =
        "text-[11px] font-mono font-semibold uppercase tracking-wider px-3 py-1 rounded-full border " +
        (lg.status === "completed"
          ? "bg-emerald-400/15 border-emerald-400/40 text-emerald-200"
          : lg.status === "archived"
          ? "bg-slate-800 border-slate-600 text-slate-300"
          : "bg-cyan-400/15 border-cyan-400/40 text-cyan-200");
    }
  }

  function renderStandings() {
    if (!standingsTbody) return;
    standingsTbody.innerHTML = (dashboard.standings || [])
      .map(function (row) {
        const t = row.team;
        const gdText = row.gd > 0 ? "+" + row.gd : String(row.gd);
        const gdCls =
          row.gd > 0 ? "text-emerald-300" : row.gd < 0 ? "text-rose-300" : "text-slate-400";
        const formDetails =
          row.form_details && row.form_details.length
            ? row.form_details
            : (row.form || []).map(function (f, idx, arr) {
                return {
                  outcome: f,
                  tooltip: idx === arr.length - 1 ? "Latest match: " + f : f,
                  is_latest: idx === arr.length - 1,
                };
              });

        const formHtml = formDetails.length
          ? formDetails
              .map(function (item) {
                const f = item.outcome;
                const isLatest = Boolean(item.is_latest);
                const fCls =
                  f === "W"
                    ? "bg-emerald-500/25 text-emerald-200 border-emerald-400/50"
                    : f === "D"
                    ? "bg-slate-700/80 text-slate-100 border-white/25"
                    : "bg-rose-500/25 text-rose-200 border-rose-400/50";
                const sizeCls = isLatest
                  ? "w-6 h-6 text-[11px] ring-2 ring-white/85 shadow-[0_0_10px_rgba(255,255,255,0.22)]"
                  : "w-5 h-5 text-[10px] opacity-65 hover:opacity-100";
                const sepHtml =
                  isLatest && formDetails.length > 1
                    ? '<span class="text-[10px] font-mono text-cyan-300/75 px-0.5 select-none" aria-hidden="true">›</span>'
                    : "";
                const latestAttrs = isLatest
                  ? ' data-form-latest="true" aria-label="Last match: ' + L.escapeHtml(item.tooltip || f) + '"'
                  : "";
                return (
                  sepHtml +
                  '<span title="' +
                  L.escapeHtml(item.tooltip || f) +
                  '"' +
                  latestAttrs +
                  ' class="inline-flex items-center justify-center rounded font-mono font-bold transition-opacity border ' +
                  sizeCls +
                  " " +
                  fCls +
                  '">' +
                  L.escapeHtml(f) +
                  "</span>"
                );
              })
              .join("")
          : '<span class="text-[11px] text-slate-500">—</span>';

        return (
          '<tr class="standings-row hover:bg-cyan-400/5 transition-colors ' +
          (row.position === 1 ? "bg-secondary/5" : "") +
          '" data-team-id="' +
          row.team_id +
          '">' +
          '<td class="py-2.5 px-2 text-center font-mono font-bold ' +
          (row.position === 1 ? "text-secondary" : "text-slate-300") +
          '">' +
          row.position +
          "</td>" +
          '<td class="py-2.5 px-2">' +
          '<button type="button" data-inspect-team-id="' +
          row.team_id +
          '" class="flex items-center gap-2.5 text-left hover:text-cyan-200 transition-colors cursor-pointer min-w-0">' +
          L.renderTeamCrest(t, "w-7 h-7") +
          '<span class="font-semibold text-white truncate max-w-[160px] sm:max-w-[220px]">' +
          L.escapeHtml(t.name) +
          "</span>" +
          "</button>" +
          "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-slate-200">' + row.played + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-emerald-300">' + row.won + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-slate-300">' + row.drawn + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-rose-300">' + row.lost + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-slate-200">' + row.gf + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums text-slate-200">' + row.ga + "</td>" +
          '<td class="py-2.5 px-1.5 text-center font-mono tabular-nums ' + gdCls + '">' + gdText + "</td>" +
          '<td class="py-2.5 px-2 text-center font-mono font-bold tabular-nums text-secondary text-sm sm:text-base">' + row.points + "</td>" +
          '<td class="py-2.5 px-2 text-right"><div class="inline-flex items-center gap-1 justify-end">' + formHtml + "</div></td>" +
          "</tr>"
        );
      })
      .join("");
  }

  function renderStatistics() {
    if (!statsContainer) return;
    const s = dashboard.statistics;
    const hmHtml = s.highest_scoring_match
      ? '<p class="text-sm font-semibold text-white">' +
        L.escapeHtml(s.highest_scoring_match.home_team.name) +
        ' <span class="text-secondary font-mono">' +
        s.highest_scoring_match.home_score +
        "–" +
        s.highest_scoring_match.away_score +
        "</span> " +
        L.escapeHtml(s.highest_scoring_match.away_team.name) +
        '</p><p class="text-[11px] text-slate-400 font-mono">Round ' +
        s.highest_scoring_match.round_number +
        " · " +
        s.highest_scoring_match.total_goals +
        " total goals</p>"
      : '<p class="text-xs text-slate-500">No completed matches yet.</p>';

    const topHtml = s.top_scoring_team
      ? '<div class="flex items-center justify-between gap-2"><div class="flex items-center gap-2 min-w-0">' +
        L.renderTeamCrest(s.top_scoring_team.team, "w-7 h-7") +
        '<span class="text-sm font-semibold text-white truncate">' +
        L.escapeHtml(s.top_scoring_team.team.name) +
        '</span></div><span class="text-sm font-mono font-bold text-emerald-300 shrink-0">' +
        s.top_scoring_team.gf +
        " GF</span></div>"
      : '<p class="text-xs text-slate-500">No completed matches yet.</p>';

    const defHtml = s.best_defensive_team
      ? '<div class="flex items-center justify-between gap-2"><div class="flex items-center gap-2 min-w-0">' +
        L.renderTeamCrest(s.best_defensive_team.team, "w-7 h-7") +
        '<span class="text-sm font-semibold text-white truncate">' +
        L.escapeHtml(s.best_defensive_team.team.name) +
        '</span></div><span class="text-sm font-mono font-bold text-cyan-200 shrink-0">' +
        s.best_defensive_team.ga +
        " GA</span></div>"
      : '<p class="text-xs text-slate-500">No completed matches yet.</p>';

    statsContainer.innerHTML =
      '<div class="grid grid-cols-2 gap-3">' +
      '<div class="rounded-xl border border-white/10 bg-slate-950/75 p-3.5">' +
      '<span class="block text-[11px] font-mono uppercase tracking-wider text-slate-400">Total Goals</span>' +
      '<span class="block text-xl font-bold text-white tabular-nums mt-1">' + s.total_goals + "</span>" +
      "</div>" +
      '<div class="rounded-xl border border-cyan-400/20 bg-slate-950/75 p-3.5">' +
      '<span class="block text-[11px] font-mono uppercase tracking-wider text-slate-400">Avg Goals / Match</span>' +
      '<span class="block text-xl font-bold text-cyan-200 tabular-nums mt-1">' + L.escapeHtml(s.average_goals_display) + "</span>" +
      "</div>" +
      "</div>" +
      '<div class="rounded-xl border border-white/10 bg-slate-950/75 p-3.5 space-y-1.5"><span class="block text-[11px] font-mono uppercase tracking-wider text-slate-400">Highest-Scoring Match</span>' + hmHtml + "</div>" +
      '<div class="rounded-xl border border-white/10 bg-slate-950/75 p-3.5 space-y-1.5"><span class="block text-[11px] font-mono uppercase tracking-wider text-slate-400">Top-Scoring Team</span>' + topHtml + "</div>" +
      '<div class="rounded-xl border border-white/10 bg-slate-950/75 p-3.5 space-y-1.5"><span class="block text-[11px] font-mono uppercase tracking-wider text-slate-400">Best Defensive Team</span>' + defHtml + "</div>";
  }

  function renderRounds() {
    if (!roundsContainer) return;
    const editable = canEditNow();
    const isDouble = dashboard.league.format === "double_round_robin";

    const roundsHtml = (dashboard.rounds || [])
      .filter(function (rnd) {
        return state.roundFilter === "all" || String(rnd.round_number) === state.roundFilter;
      })
      .map(function (rnd) {
        const visibleFixtures = (rnd.fixtures || []).filter(function (fx) {
          return state.statusFilter === "all" || fx.status === state.statusFilter;
        });

        if (visibleFixtures.length === 0 && state.statusFilter !== "all") {
          return "";
        }

        const byeHtml = rnd.bye_team
          ? '<div class="inline-flex items-center gap-2 text-xs px-3 py-1 rounded-full border border-amber-400/30 bg-amber-500/10 text-amber-200">' +
            '<span class="font-mono uppercase text-[10px]">Bye:</span>' +
            L.renderTeamCrest(rnd.bye_team, "w-4 h-4") +
            '<span class="font-semibold">' + L.escapeHtml(rnd.bye_team.name) + "</span>" +
            "</div>"
          : "";

        const legHtml = isDouble
          ? '<span class="text-[11px] font-mono px-2 py-0.5 rounded-full border border-white/10 bg-white/5 text-slate-300">Leg ' + rnd.leg + "</span>"
          : "";

        const fxList = visibleFixtures
          .map(function (fx, fxIdx) {
            const isCompleted = fx.status === "completed";
            const statusBadge = isCompleted
              ? '<span class="font-mono font-bold text-sm sm:text-base text-secondary">' +
                fx.home_score +
                " - " +
                fx.away_score +
                "</span>"
              : '<span class="font-mono text-[11px] uppercase ' +
                (fx.status === "postponed"
                  ? "text-amber-300"
                  : fx.status === "cancelled"
                  ? "text-rose-300"
                  : "text-slate-300") +
                '">' +
                L.escapeHtml(fx.status_label) +
                "</span>";

            let controlsHtml = "";
            if (editable) {
              const hsVal = fx.home_score !== null && fx.home_score !== undefined ? fx.home_score : "";
              const asVal = fx.away_score !== null && fx.away_score !== undefined ? fx.away_score : "";
              controlsHtml =
                '<div class="pt-3 lg:pt-0 lg:pl-3 border-t lg:border-t-0 lg:border-l border-white/10 flex flex-wrap items-center justify-end gap-2 print:hidden">' +
                '<div class="flex items-center gap-1">' +
                '<input type="number" min="0" max="99" value="' + hsVal + '" placeholder="H" aria-label="Home score for ' + L.escapeHtml(fx.home_team.name) + '" data-home-score-for="' + fx.id + '" class="w-12 rounded-lg border border-slate-700 bg-slate-950 text-white font-mono text-center py-1 text-xs">' +
                '<span class="text-slate-400 font-mono text-xs">:</span>' +
                '<input type="number" min="0" max="99" value="' + asVal + '" placeholder="A" aria-label="Away score for ' + L.escapeHtml(fx.away_team.name) + '" data-away-score-for="' + fx.id + '" class="w-12 rounded-lg border border-slate-700 bg-slate-950 text-white font-mono text-center py-1 text-xs">' +
                '<button type="button" data-save-result-id="' + fx.id + '" class="px-3 py-1 rounded-full text-[11px] font-bold btn-futuristic-gold cursor-pointer">' +
                (isCompleted ? "Update" : "Save") +
                "</button>" +
                "</div>" +
                (isCompleted
                  ? '<button type="button" data-delete-result-id="' + fx.id + '" title="Delete recorded result" class="px-2.5 py-1 rounded-full text-[11px] font-medium border border-rose-400/35 text-rose-200 hover:bg-rose-500/15 cursor-pointer">Clear Score</button>'
                  : "") +
                '<details class="relative">' +
                '<summary class="list-none px-2.5 py-1 rounded-full text-[11px] font-medium border border-white/15 bg-slate-950/70 text-slate-300 hover:text-white hover:border-cyan-400/40 cursor-pointer">Schedule</summary>' +
                '<div class="mt-2 p-3 rounded-xl border border-cyan-400/25 bg-slate-950/95 space-y-2 min-w-[230px] shadow-2xl z-20">' +
                '<div><label class="block text-[10px] font-mono text-slate-400 mb-1">Match Date &amp; Time</label>' +
                '<input type="datetime-local" value="' + L.escapeHtml(fx.match_date_input || "") + '" data-date-for="' + fx.id + '" class="w-full rounded-lg border border-slate-700 bg-slate-900 text-white px-2 py-1 text-xs">' +
                "</div>" +
                '<div><label class="block text-[10px] font-mono text-slate-400 mb-1">Status</label>' +
                '<select data-status-for="' + fx.id + '" class="w-full rounded-lg border border-slate-700 bg-slate-900 text-white px-2 py-1 text-xs">' +
                '<option value="scheduled"' + (fx.status === "scheduled" ? " selected" : "") + ">Scheduled</option>" +
                '<option value="postponed"' + (fx.status === "postponed" ? " selected" : "") + ">Postponed</option>" +
                '<option value="cancelled"' + (fx.status === "cancelled" ? " selected" : "") + ">Cancelled</option>" +
                (isCompleted ? '<option value="completed" selected>Completed</option>' : "") +
                "</select>" +
                "</div>" +
                '<button type="button" data-save-schedule-id="' + fx.id + '" class="w-full py-1.5 rounded-full text-[11px] font-semibold border border-cyan-400/40 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25 cursor-pointer">Apply Schedule</button>' +
                "</div>" +
                "</details>" +
                (state.statusFilter === "all" && visibleFixtures.length > 1
                  ? '<div class="inline-flex items-center gap-1">' +
                    '<button type="button" data-move-fixture-id="' + fx.id + '" data-round="' + rnd.round_number + '" data-dir="up"' + (fxIdx === 0 ? " disabled" : "") + ' title="Move fixture up" class="w-6 h-6 rounded-full border border-white/10 text-[11px] text-slate-300 hover:border-cyan-400/40 disabled:opacity-30 cursor-pointer">↑</button>' +
                    '<button type="button" data-move-fixture-id="' + fx.id + '" data-round="' + rnd.round_number + '" data-dir="down"' + (fxIdx === visibleFixtures.length - 1 ? " disabled" : "") + ' title="Move fixture down" class="w-6 h-6 rounded-full border border-white/10 text-[11px] text-slate-300 hover:border-cyan-400/40 disabled:opacity-30 cursor-pointer">↓</button>' +
                    "</div>"
                  : "") +
                "</div>";
            }

            return (
              '<div class="fixture-row rounded-xl border border-white/10 bg-slate-900/75 p-3 sm:p-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3" data-fixture-id="' +
              fx.id +
              '" data-status="' +
              fx.status +
              '">' +
              '<div class="flex-1 min-w-0 space-y-1">' +
              '<div class="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 sm:gap-3">' +
              '<div class="flex items-center justify-end gap-2 min-w-0 text-right">' +
              '<span class="text-xs sm:text-sm font-semibold text-white truncate">' + L.escapeHtml(fx.home_team.name) + "</span>" +
              L.renderTeamCrest(fx.home_team, "w-7 h-7") +
              "</div>" +
              '<div class="px-2.5 py-1 rounded-lg border border-cyan-400/20 bg-slate-950/90 text-center min-w-[74px]">' +
              statusBadge +
              "</div>" +
              '<div class="flex items-center gap-2 min-w-0">' +
              L.renderTeamCrest(fx.away_team, "w-7 h-7") +
              '<span class="text-xs sm:text-sm font-semibold text-white truncate">' + L.escapeHtml(fx.away_team.name) + "</span>" +
              "</div>" +
              "</div>" +
              (fx.match_date_display
                ? '<p class="text-[11px] font-mono text-cyan-300/75 text-center">' + L.escapeHtml(fx.match_date_display) + "</p>"
                : "") +
              "</div>" +
              controlsHtml +
              "</div>"
            );
          })
          .join("");

        return (
          '<div class="round-card rounded-2xl border border-white/10 bg-slate-950/60 p-4 sm:p-5 space-y-3" data-round-number="' +
          rnd.round_number +
          '">' +
          '<div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-white/10">' +
          '<div class="flex items-center gap-2">' +
          '<span class="text-xs font-mono font-bold uppercase tracking-wider px-2.5 py-1 rounded-md bg-cyan-400/10 border border-cyan-400/25 text-cyan-200">Round ' +
          rnd.round_number +
          "</span>" +
          legHtml +
          "</div>" +
          byeHtml +
          "</div>" +
          '<div class="space-y-2.5">' +
          fxList +
          "</div>" +
          "</div>"
        );
      })
      .filter(Boolean)
      .join("");

    roundsContainer.innerHTML =
      roundsHtml ||
      '<div class="rounded-xl border border-white/10 bg-slate-950/60 p-6 text-center text-xs text-slate-400">No fixtures match the selected filter.</div>';
  }

  function renderTeamPerformance() {
    if (!teamSelect || !teamPerfBody) return;
    const standings = dashboard.standings || [];
    if (!standings.length) return;

    if (!state.selectedTeamId || !dashboard.team_performances[String(state.selectedTeamId)]) {
      state.selectedTeamId = standings[0].team_id;
    }

    teamSelect.innerHTML = standings
      .map(function (row) {
        const sel = row.team_id === state.selectedTeamId ? " selected" : "";
        return (
          '<option value="' + row.team_id + '" class="bg-slate-950"' + sel + ">#" +
          row.position +
          " " +
          L.escapeHtml(row.team.name) +
          " (" +
          row.points +
          " pts)</option>"
        );
      })
      .join("");

    const tp = dashboard.team_performances[String(state.selectedTeamId)];
    if (!tp) return;

    const matchesHtml = (tp.matches || [])
      .map(function (m) {
        let rightHtml = '<span class="text-slate-400">' + L.escapeHtml(m.status_label) + "</span>";
        if (m.status === "completed") {
          const outCls =
            m.outcome === "W"
              ? "bg-emerald-500/20 text-emerald-300"
              : m.outcome === "D"
              ? "bg-slate-700 text-slate-200"
              : "bg-rose-500/20 text-rose-300";
          rightHtml =
            '<span class="font-bold text-white">' +
            m.team_score +
            " - " +
            m.opponent_score +
            '</span><span class="px-2 py-0.5 rounded text-[10px] font-bold ' +
            outCls +
            '">' +
            L.escapeHtml(m.outcome) +
            "</span>";
        }
        return (
          '<div class="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 bg-slate-950/70 px-3.5 py-2.5 text-xs">' +
          '<div class="flex items-center gap-2.5 min-w-0">' +
          '<span class="font-mono text-slate-400">R' + m.round_number + "</span>" +
          '<span class="px-2 py-0.5 rounded bg-white/5 border border-white/10 text-[10px] font-mono uppercase text-slate-300">' + L.escapeHtml(m.venue) + "</span>" +
          L.renderTeamCrest(m.opponent, "w-6 h-6") +
          '<span class="font-semibold text-white truncate">vs ' + L.escapeHtml(m.opponent.name) + "</span>" +
          "</div>" +
          '<div class="flex items-center gap-2.5 font-mono">' + rightHtml + "</div>" +
          "</div>"
        );
      })
      .join("");

    teamPerfBody.innerHTML =
      '<div class="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-cyan-400/20 bg-slate-950/75 p-4">' +
      '<div class="flex items-center gap-3.5 min-w-0">' +
      L.renderTeamCrest(tp.team, "w-12 h-12") +
      '<div class="min-w-0">' +
      '<h3 class="text-base sm:text-lg font-bold text-white truncate">' + L.escapeHtml(tp.team.name) + "</h3>" +
      '<p class="text-xs text-slate-400">' + L.escapeHtml(tp.team.country) + " · " + L.escapeHtml(tp.team.division) + " · " + L.escapeHtml(tp.team.strength) + "★</p>" +
      "</div>" +
      "</div>" +
      '<div class="flex flex-wrap items-center gap-3 text-center">' +
      '<div class="px-3 py-1.5 rounded-lg border border-white/10 bg-slate-900/80"><span class="block text-[10px] font-mono text-slate-400">POS</span><span class="font-mono font-bold text-secondary">#' + tp.position + "</span></div>" +
      '<div class="px-3 py-1.5 rounded-lg border border-white/10 bg-slate-900/80"><span class="block text-[10px] font-mono text-slate-400">P</span><span class="font-mono font-bold text-white">' + tp.played + "</span></div>" +
      '<div class="px-3 py-1.5 rounded-lg border border-white/10 bg-slate-900/80"><span class="block text-[10px] font-mono text-slate-400">W-D-L</span><span class="font-mono font-bold text-white">' + tp.won + "-" + tp.drawn + "-" + tp.lost + "</span></div>" +
      '<div class="px-3 py-1.5 rounded-lg border border-white/10 bg-slate-900/80"><span class="block text-[10px] font-mono text-slate-400">GF/GA</span><span class="font-mono font-bold text-white">' + tp.gf + "/" + tp.ga + "</span></div>" +
      '<div class="px-3 py-1.5 rounded-lg border border-white/10 bg-slate-900/80"><span class="block text-[10px] font-mono text-slate-400">GD</span><span class="font-mono font-bold text-cyan-200">' + tp.gd + "</span></div>" +
      '<div class="px-3 py-1.5 rounded-lg border border-secondary/35 bg-secondary/10"><span class="block text-[10px] font-mono text-secondary">PTS</span><span class="font-mono font-bold text-secondary">' + tp.points + "</span></div>" +
      "</div>" +
      "</div>" +
      '<div class="space-y-2">' + matchesHtml + "</div>";
  }

  let confettiTimer = null;
  function launchConfetti() {
    if (!confettiCanvas) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const ctx = confettiCanvas.getContext("2d");
    if (!ctx) return;

    confettiCanvas.classList.remove("hidden");
    const dpr = window.devicePixelRatio || 1;
    const width = window.innerWidth;
    const height = window.innerHeight;
    confettiCanvas.width = width * dpr;
    confettiCanvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const colors = ["#edb607", "#fde047", "#22d3ee", "#34d399", "#ffffff"];
    const pieces = [];
    for (let i = 0; i < 120; i += 1) {
      pieces.push({
        x: Math.random() * width,
        y: -20 - Math.random() * height * 0.4,
        w: 6 + Math.random() * 6,
        h: 4 + Math.random() * 5,
        vx: (Math.random() - 0.5) * 3.5,
        vy: 2.8 + Math.random() * 4.2,
        rot: Math.random() * Math.PI * 2,
        vrot: (Math.random() - 0.5) * 0.18,
        color: colors[i % colors.length],
      });
    }

    if (confettiTimer) cancelAnimationFrame(confettiTimer);
    const startMs = performance.now();

    function frame(now) {
      const elapsed = now - startMs;
      ctx.clearRect(0, 0, width, height);
      const alpha = elapsed > 2600 ? Math.max(0, 1 - (elapsed - 2600) / 1000) : 1;
      ctx.globalAlpha = alpha;

      for (let i = 0; i < pieces.length; i += 1) {
        const p = pieces[i];
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.04;
        p.rot += p.vrot;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      }

      if (elapsed < 3600) {
        confettiTimer = requestAnimationFrame(frame);
      } else {
        ctx.clearRect(0, 0, width, height);
        confettiCanvas.classList.add("hidden");
        confettiTimer = null;
      }
    }

    confettiTimer = requestAnimationFrame(frame);
  }

  function renderFinale(shouldCelebrate) {
    if (!finaleSection) return;
    const fn = dashboard.finale;
    if (!fn) {
      finaleSection.classList.add("hidden");
      finaleSection.innerHTML = "";
      if (jumpFinaleLink) jumpFinaleLink.classList.add("hidden");
      return;
    }

    if (jumpFinaleLink) jumpFinaleLink.classList.remove("hidden");
    finaleSection.classList.remove("hidden");

    const podiumHtml = (fn.podium || [])
      .map(function (entry) {
        const cardCls =
          entry.rank === 1
            ? "order-1 sm:order-2 sm:min-h-[290px] bg-gradient-to-b from-secondary/15 via-slate-900/90 to-slate-950/95 border-secondary/60 shadow-[0_0_36px_rgba(237,182,7,0.2)]"
            : entry.rank === 2
            ? "order-2 sm:order-1 sm:min-h-[250px] bg-gradient-to-b from-cyan-400/10 via-slate-900/90 to-slate-950/95 border-cyan-400/40"
            : "order-3 sm:min-h-[225px] bg-gradient-to-b from-amber-500/10 via-slate-900/90 to-slate-950/95 border-amber-400/35";
        const pillCls =
          entry.rank === 1
            ? "bg-secondary/25 border-secondary/60 text-secondary"
            : entry.rank === 2
            ? "bg-cyan-400/15 border-cyan-400/40 text-cyan-200"
            : "bg-amber-500/15 border-amber-400/40 text-amber-200";
        const crownHtml =
          entry.rank === 1
            ? '<svg class="w-7 h-7 text-secondary drop-shadow-[0_0_10px_rgba(237,182,7,0.7)]" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M5 16L3 5l5.5 5L12 4l3.5 6L21 5l-2 11H5zm14 3c0 .6-.4 1-1 1H6c-.6 0-1-.4-1-1v-1h14v1z"/></svg>'
            : "";

        return (
          '<div class="podium-slot rounded-2xl border p-5 flex flex-col items-center text-center gap-3 relative ' +
          cardCls +
          '" data-podium-rank="' +
          entry.rank +
          '">' +
          '<span class="px-3 py-1 rounded-full text-[11px] font-mono font-bold uppercase tracking-wider border ' +
          pillCls +
          '">#' +
          entry.rank +
          " · " +
          L.escapeHtml(entry.medal_label) +
          "</span>" +
          crownHtml +
          L.renderTeamCrest(entry.team, "w-16 h-16") +
          '<div class="w-full">' +
          '<p class="text-base sm:text-lg font-extrabold text-white truncate">' +
          L.escapeHtml(entry.team.name) +
          "</p>" +
          '<p class="text-xs text-slate-400 truncate">' +
          L.escapeHtml(entry.team.country) +
          " · " +
          L.escapeHtml(entry.team.division) +
          "</p>" +
          "</div>" +
          '<div class="w-full pt-2 border-t border-white/10 flex items-center justify-center gap-3 text-xs font-mono">' +
          '<span class="font-bold text-secondary">' + entry.points + " Pts</span>" +
          '<span class="text-slate-300">' + entry.won + "-" + entry.drawn + "-" + entry.lost + "</span>" +
          '<span class="text-cyan-200">' + L.escapeHtml(entry.gd_display) + " GD</span>" +
          "</div>" +
          "</div>"
        );
      })
      .join("");

    const aw = fn.awards || {};
    const awardsHtml = [
      aw.golden_boot
        ? '<div class="rounded-xl border border-emerald-400/25 bg-slate-950/75 p-4 space-y-1"><span class="block text-[10px] font-mono uppercase tracking-wider text-emerald-300">Golden Boot Attack</span><p class="text-sm font-bold text-white truncate">' +
          L.escapeHtml(aw.golden_boot.team.name) +
          '</p><p class="text-xs font-mono text-slate-300">' +
          aw.golden_boot.gf +
          " goals scored</p></div>"
        : "",
      aw.golden_glove
        ? '<div class="rounded-xl border border-cyan-400/25 bg-slate-950/75 p-4 space-y-1"><span class="block text-[10px] font-mono uppercase tracking-wider text-cyan-300">Brick Wall Defense</span><p class="text-sm font-bold text-white truncate">' +
          L.escapeHtml(aw.golden_glove.team.name) +
          '</p><p class="text-xs font-mono text-slate-300">' +
          aw.golden_glove.ga +
          " conceded · " +
          (aw.golden_glove.clean_sheets || 0) +
          " clean sheet(s)</p></div>"
        : "",
      aw.biggest_win
        ? '<div class="rounded-xl border border-amber-400/25 bg-slate-950/75 p-4 space-y-1"><span class="block text-[10px] font-mono uppercase tracking-wider text-amber-300">Biggest Blowout</span><p class="text-sm font-bold text-white truncate">' +
          L.escapeHtml(aw.biggest_win.winner.name) +
          " " +
          aw.biggest_win.winner_score +
          "-" +
          aw.biggest_win.loser_score +
          '</p><p class="text-xs font-mono text-slate-300">vs ' +
          L.escapeHtml(aw.biggest_win.loser.name) +
          " (R" +
          aw.biggest_win.round_number +
          ")</p></div>"
        : "",
      aw.highest_scoring_match
        ? '<div class="rounded-xl border border-white/15 bg-slate-950/75 p-4 space-y-1"><span class="block text-[10px] font-mono uppercase tracking-wider text-secondary">Goal Fest</span><p class="text-sm font-bold text-white truncate">' +
          L.escapeHtml(aw.highest_scoring_match.home_team.name) +
          " " +
          aw.highest_scoring_match.home_score +
          "-" +
          aw.highest_scoring_match.away_score +
          " " +
          L.escapeHtml(aw.highest_scoring_match.away_team.name) +
          '</p><p class="text-xs font-mono text-slate-300">' +
          aw.highest_scoring_match.total_goals +
          " total goals (R" +
          aw.highest_scoring_match.round_number +
          ")</p></div>"
        : "",
    ].join("");

    const roastsHtml = (fn.roasts || [])
      .map(function (roast) {
        const toneCls =
          roast.tone === "gold"
            ? "bg-secondary/20 border-secondary/50 text-secondary"
            : roast.tone === "rose"
            ? "bg-rose-500/15 border-rose-400/40 text-rose-200"
            : roast.tone === "amber"
            ? "bg-amber-500/15 border-amber-400/40 text-amber-200"
            : roast.tone === "emerald"
            ? "bg-emerald-500/15 border-emerald-400/40 text-emerald-200"
            : "bg-cyan-500/15 border-cyan-400/40 text-cyan-200";
        return (
          '<article class="roast-card rounded-xl border border-white/10 bg-slate-950/80 p-4 flex items-start gap-3">' +
          (roast.team ? L.renderTeamCrest(roast.team, "w-10 h-10") : "") +
          '<div class="min-w-0 space-y-1">' +
          '<span class="inline-block text-[10px] font-mono font-bold uppercase tracking-wider px-2 py-0.5 rounded-full border ' +
          toneCls +
          '">' +
          L.escapeHtml(roast.tag) +
          "</span>" +
          '<h4 class="text-sm font-bold text-white">' +
          L.escapeHtml(roast.headline) +
          "</h4>" +
          '<p class="text-xs text-slate-300 leading-relaxed">' +
          L.escapeHtml(roast.body) +
          "</p>" +
          "</div>" +
          "</article>"
        );
      })
      .join("");

    finaleSection.innerHTML =
      '<div class="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 pb-4">' +
      "<div>" +
      '<span class="inline-flex items-center gap-2 text-[11px] font-mono font-semibold uppercase tracking-[0.2em] text-secondary">' +
      '<span class="h-2 w-2 rounded-full bg-secondary shadow-[0_0_10px_rgba(237,182,7,0.9)]" aria-hidden="true"></span>' +
      "Season Complete · Final Ceremony" +
      "</span>" +
      '<h2 class="text-xl sm:text-2xl font-extrabold text-white mt-1">' +
      L.escapeHtml(fn.champion.team.name) +
      " — League Champions!" +
      "</h2>" +
      "</div>" +
      '<button type="button" id="replay-celebration-btn" class="px-4 py-2 rounded-full text-xs font-bold btn-futuristic-gold cursor-pointer print:hidden">Celebrate Again</button>' +
      "</div>" +
      '<div class="grid grid-cols-1 sm:grid-cols-3 gap-4 items-end pt-2">' +
      podiumHtml +
      "</div>" +
      '<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">' +
      awardsHtml +
      "</div>" +
      (roastsHtml
        ? '<div class="space-y-3"><div><h3 class="text-sm font-mono font-semibold uppercase tracking-[0.18em] text-cyan-200">End-of-Season Roasts &amp; Banter</h3><p class="text-xs text-slate-400">Generated strictly from this league\'s actual results and table chaos</p></div><div class="grid grid-cols-1 md:grid-cols-2 gap-3.5">' +
          roastsHtml +
          "</div></div>"
        : "");

    if (shouldCelebrate) {
      launchConfetti();
    }
  }

  let wasCompleted = Boolean(dashboard.finale);

  function renderAll(message) {
    const isNowCompleted = Boolean(dashboard.finale);
    const newlyCompleted = !wasCompleted && isNowCompleted;
    wasCompleted = isNowCompleted;

    renderOverview();
    renderFinale(newlyCompleted);
    renderStandings();
    renderStatistics();
    renderRounds();
    renderTeamPerformance();
    if (message) showFeedback(message, false);
    if (newlyCompleted && finaleSection) {
      finaleSection.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  if (finaleSection) {
    finaleSection.addEventListener("click", function (event) {
      if (event.target.closest("#replay-celebration-btn")) {
        launchConfetti();
      }
    });
  }

  if (standingsTbody) {
    standingsTbody.addEventListener("click", function (event) {
      const btn = event.target.closest("[data-inspect-team-id]");
      if (!btn) return;
      state.selectedTeamId = parseInt(btn.getAttribute("data-inspect-team-id"), 10);
      renderTeamPerformance();
      const sec = document.getElementById("sec-team-performance");
      if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  if (teamSelect) {
    teamSelect.addEventListener("change", function () {
      state.selectedTeamId = parseInt(teamSelect.value, 10);
      renderTeamPerformance();
    });
  }

  filterBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.statusFilter = btn.getAttribute("data-fixture-status-filter") || "all";
      filterBtns.forEach(function (b) {
        const active = b === btn;
        b.classList.toggle("pill-active-gold", active);
        b.classList.toggle("border-secondary", active);
        b.classList.toggle("text-slate-300", !active);
      });
      renderRounds();
    });
  });

  if (roundFilterSelect) {
    roundFilterSelect.addEventListener("change", function () {
      state.roundFilter = roundFilterSelect.value || "all";
      renderRounds();
    });
  }

  if (roundsContainer) {
    roundsContainer.addEventListener("click", async function (event) {
      if (state.isBusy) return;

      const saveBtn = event.target.closest("[data-save-result-id]");
      if (saveBtn) {
        const fid = saveBtn.getAttribute("data-save-result-id");
        const hInput = roundsContainer.querySelector('[data-home-score-for="' + fid + '"]');
        const aInput = roundsContainer.querySelector('[data-away-score-for="' + fid + '"]');
        state.isBusy = true;
        saveBtn.disabled = true;
        try {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/fixtures/" + fid + "/result/", {
            home_score: hInput ? hInput.value : "",
            away_score: aInput ? aInput.value : "",
            selected_team_id: state.selectedTeamId,
          });
          if (res.ok && res.data.success) {
            dashboard = res.data.dashboard;
            renderAll("Result saved and standings updated.");
          } else {
            showFeedback(res.data.error_message || "Could not save match result.", true);
            saveBtn.disabled = false;
          }
        } finally {
          state.isBusy = false;
        }
        return;
      }

      const delBtn = event.target.closest("[data-delete-result-id]");
      if (delBtn) {
        const fid = delBtn.getAttribute("data-delete-result-id");
        state.isBusy = true;
        delBtn.disabled = true;
        try {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/fixtures/" + fid + "/delete-result/", {
            selected_team_id: state.selectedTeamId,
          });
          if (res.ok && res.data.success) {
            dashboard = res.data.dashboard;
            renderAll("Match result cleared and standings recalculated.");
          } else {
            showFeedback(res.data.error_message || "Could not clear match result.", true);
            delBtn.disabled = false;
          }
        } finally {
          state.isBusy = false;
        }
        return;
      }

      const schedBtn = event.target.closest("[data-save-schedule-id]");
      if (schedBtn) {
        const fid = schedBtn.getAttribute("data-save-schedule-id");
        const dateEl = roundsContainer.querySelector('[data-date-for="' + fid + '"]');
        const statusEl = roundsContainer.querySelector('[data-status-for="' + fid + '"]');
        state.isBusy = true;
        schedBtn.disabled = true;
        try {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/fixtures/" + fid + "/schedule/", {
            match_date: dateEl ? dateEl.value : "",
            status: statusEl ? statusEl.value : "scheduled",
            selected_team_id: state.selectedTeamId,
          });
          if (res.ok && res.data.success) {
            dashboard = res.data.dashboard;
            renderAll("Fixture schedule updated.");
          } else {
            showFeedback(res.data.error_message || "Could not update schedule.", true);
            schedBtn.disabled = false;
          }
        } finally {
          state.isBusy = false;
        }
        return;
      }

      const moveBtn = event.target.closest("[data-move-fixture-id]");
      if (moveBtn) {
        const fid = parseInt(moveBtn.getAttribute("data-move-fixture-id"), 10);
        const rNum = parseInt(moveBtn.getAttribute("data-round"), 10);
        const dir = moveBtn.getAttribute("data-dir");
        const rnd = (dashboard.rounds || []).find(function (r) { return r.round_number === rNum; });
        if (!rnd) return;
        const ids = rnd.fixtures.map(function (f) { return f.id; });
        const idx = ids.indexOf(fid);
        const swapIdx = dir === "up" ? idx - 1 : idx + 1;
        if (idx < 0 || swapIdx < 0 || swapIdx >= ids.length) return;
        const tmp = ids[idx];
        ids[idx] = ids[swapIdx];
        ids[swapIdx] = tmp;

        state.isBusy = true;
        try {
          const res = await L.apiPost("/api/leagues/" + leagueId + "/fixtures/reorder/", {
            round_number: rNum,
            fixture_ids: ids,
            selected_team_id: state.selectedTeamId,
          });
          if (res.ok && res.data.success) {
            dashboard = res.data.dashboard;
            renderAll("Fixture order updated.");
          } else {
            showFeedback(res.data.error_message || "Could not reorder fixtures.", true);
          }
        } finally {
          state.isBusy = false;
        }
      }
    });
  }

  if (copyShareBtn) {
    copyShareBtn.addEventListener("click", async function () {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(shareUrl);
        }
        showFeedback("Public share link copied: " + shareUrl, false);
      } catch (_) {
        showFeedback("Public share URL: " + shareUrl, false);
      }
    });
  }

  if (archiveBtn) {
    archiveBtn.addEventListener("click", async function () {
      const res = await L.apiPost("/api/leagues/" + leagueId + "/archive/", {});
      if (res.ok && res.data.success) {
        window.location.reload();
      } else {
        showFeedback(res.data.error_message || "Could not archive league.", true);
      }
    });
  }

  if (unarchiveBtn) {
    unarchiveBtn.addEventListener("click", async function () {
      const res = await L.apiPost("/api/leagues/" + leagueId + "/unarchive/", {});
      if (res.ok && res.data.success) {
        window.location.reload();
      } else {
        showFeedback(res.data.error_message || "Could not restore league.", true);
      }
    });
  }

  if (deleteBtn) {
    deleteBtn.addEventListener("click", async function () {
      if (!deleteBtn.dataset.armed) {
        deleteBtn.dataset.armed = "1";
        deleteBtn.textContent = "Confirm Delete?";
        setTimeout(function () {
          if (deleteBtn.dataset.armed) {
            delete deleteBtn.dataset.armed;
            deleteBtn.textContent = "Delete";
          }
        }, 3500);
        return;
      }
      const res = await L.apiPost("/api/leagues/" + leagueId + "/delete/", {});
      if (res.ok && res.data.success) {
        window.location.href = res.data.redirect_url;
      } else {
        showFeedback(res.data.error_message || "Could not delete league.", true);
      }
    });
  }

  renderAll("");
  if (dashboard.finale) {
    launchConfetti();
  }
})();
