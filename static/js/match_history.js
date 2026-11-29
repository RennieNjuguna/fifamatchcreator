(function () {
  const excludeToggle = document.getElementById("history-exclude-toggle");
  const excludeLabel = document.getElementById("history-exclude-label");
  const excludeTeamsToggle = document.getElementById("history-exclude-teams-toggle");
  const excludeTeamsLabel = document.getElementById("history-exclude-teams-label");
  const resetExclusionsBtn = document.getElementById("reset-exclusions-btn");
  const clearHistoryBtn = document.getElementById("clear-history-btn");
  const feedbackEl = document.getElementById("history-feedback");
  const batchesContainer = document.getElementById("history-batches-container");

  const statTotal = document.getElementById("stat-total-matches");
  const statCurrent = document.getElementById("stat-current-matches");
  const statPrevious = document.getElementById("stat-previous-matches");
  const statExcluded = document.getElementById("stat-excluded-pairings");
  const statExcludedTeams = document.getElementById("stat-excluded-teams");
  const navHistoryBadge = document.getElementById("nav-history-badge");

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

  function showFeedback(message, tone) {
    if (!feedbackEl) return;
    feedbackEl.textContent = message;
    feedbackEl.classList.remove(
      "hidden",
      "border-blue-400/40",
      "bg-blue-500/10",
      "text-blue-200",
      "border-amber-400/40",
      "bg-amber-500/10",
      "text-amber-200",
      "border-red-400/40",
      "bg-red-500/10",
      "text-red-200"
    );
    if (tone === "info") {
      feedbackEl.classList.add("border-blue-400/40", "bg-blue-500/10", "text-blue-200");
    } else if (tone === "warn") {
      feedbackEl.classList.add("border-amber-400/40", "bg-amber-500/10", "text-amber-200");
    } else {
      feedbackEl.classList.add("border-red-400/40", "bg-red-500/10", "text-red-200");
    }
  }

  function updateSummaryStats(data) {
    if (statTotal && typeof data.total_matches === "number") statTotal.textContent = String(data.total_matches);
    if (statCurrent && typeof data.current_session_matches === "number") statCurrent.textContent = String(data.current_session_matches);
    if (statPrevious && typeof data.previous_session_matches === "number") statPrevious.textContent = String(data.previous_session_matches);
    if (statExcluded && typeof data.excluded_pairings_count === "number") statExcluded.textContent = String(data.excluded_pairings_count);
    if (statExcludedTeams && typeof data.excluded_teams_count === "number") statExcludedTeams.textContent = String(data.excluded_teams_count);
    if (navHistoryBadge && typeof data.total_matches === "number") {
      navHistoryBadge.textContent = String(data.total_matches);
      navHistoryBadge.classList.toggle("hidden", data.total_matches === 0);
    }
  }

  function renderEmptyStateIfNeeded() {
    if (!batchesContainer) return;
    const remainingBatches = batchesContainer.querySelectorAll(".history-batch-card");
    if (remainingBatches.length === 0) {
      batchesContainer.innerHTML =
        '<div id="history-empty-state" class="rounded-2xl border border-white/10 bg-black/75 backdrop-blur-sm p-10 text-center">' +
        '<p class="text-base font-semibold text-white mb-2">No generated matches recorded yet</p>' +
        '<p class="text-sm text-zinc-400 mb-6">Head to the Match Generator to draw your first Club vs Club or Country vs Country match-up.</p>' +
        '<a href="/match-generator" class="inline-block py-2.5 px-6 rounded-full font-semibold text-primary bg-secondary hover:opacity-85 transition-opacity">Go to Match Generator</a>' +
        "</div>";
    }
  }

  if (excludeToggle) {
    excludeToggle.addEventListener("change", async function () {
      const enabled = excludeToggle.checked;
      try {
        const resp = await fetch("/api/preferences/", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ exclude_previous: enabled }),
        });
        const data = await resp.json();
        updateSummaryStats(data);
        if (excludeLabel) {
          excludeLabel.textContent = enabled ? "(Enabled)" : "(Disabled)";
        }
        showFeedback(
          enabled
            ? "Exclude Previous Pairings is now enabled for future match generation."
            : "Exclude Previous Pairings is now disabled.",
          "info"
        );
      } catch (_) {
        showFeedback("Could not update exclusion preference.", "error");
      }
    });
  }

  if (excludeTeamsToggle) {
    excludeTeamsToggle.addEventListener("change", async function () {
      const enabled = excludeTeamsToggle.checked;
      try {
        const resp = await fetch("/api/preferences/", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({ exclude_played_teams: enabled }),
        });
        const data = await resp.json();
        updateSummaryStats(data);
        if (excludeTeamsLabel) {
          excludeTeamsLabel.textContent = enabled ? "(Enabled)" : "(Disabled)";
        }
        showFeedback(
          enabled
            ? "Exclude Played Teams is now enabled — played teams cannot appear again."
            : "Exclude Played Teams is now disabled.",
          "info"
        );
      } catch (_) {
        showFeedback("Could not update team exclusion preference.", "error");
      }
    });
  }

  if (resetExclusionsBtn) {
    resetExclusionsBtn.addEventListener("click", async function () {
      try {
        const resp = await fetch("/api/exclusions/reset/", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": getCsrfToken() },
        });
        const data = await resp.json();
        updateSummaryStats(data);
        showFeedback(
          "Exclusion list reset (" +
            data.deleted_count +
            " pairing(s) cleared). Match history records were preserved.",
          "info"
        );
      } catch (_) {
        showFeedback("Could not reset exclusion list.", "error");
      }
    });
  }

  if (clearHistoryBtn) {
    clearHistoryBtn.addEventListener("click", async function () {
      try {
        const resp = await fetch("/api/history/clear/", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": getCsrfToken() },
        });
        const data = await resp.json();
        updateSummaryStats(data);
        if (batchesContainer) batchesContainer.innerHTML = "";
        renderEmptyStateIfNeeded();
        showFeedback(
          "Cleared " +
            data.deleted_count +
            " match history record(s). Preferences and exclusion list remain intact.",
          "warn"
        );
      } catch (_) {
        showFeedback("Could not clear match history.", "error");
      }
    });
  }

  if (batchesContainer) {
    batchesContainer.addEventListener("click", async function (event) {
      const btn = event.target.closest("[data-delete-match-id]");
      if (!btn) return;
      const matchId = btn.getAttribute("data-delete-match-id");
      btn.disabled = true;

      try {
        const resp = await fetch("/api/history/delete-match/" + matchId + "/", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": getCsrfToken() },
        });
        const data = await resp.json();
        if (data.success) {
          const row = btn.closest(".history-match-row");
          const batchCard = btn.closest(".history-batch-card");
          if (row) row.remove();
          if (batchCard && batchCard.querySelectorAll(".history-match-row").length === 0) {
            batchCard.remove();
          }
          updateSummaryStats(data);
          renderEmptyStateIfNeeded();
          showFeedback("Match record removed from history.", "info");
        } else {
          btn.disabled = false;
        }
      } catch (_) {
        btn.disabled = false;
        showFeedback("Could not remove match record.", "error");
      }
    });
  }
})();
