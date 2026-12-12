(function () {
  const grid = document.getElementById("leagues-grid");
  const feedbackEl = document.getElementById("leagues-list-feedback");
  if (!grid || !window.FMCLeague) return;

  function showFeedback(message, isError) {
    if (!feedbackEl) return;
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

  grid.addEventListener("click", async function (event) {
    const shareBtn = event.target.closest("[data-copy-share-url]");
    if (shareBtn) {
      const url = shareBtn.getAttribute("data-copy-share-url");
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(url);
        }
        showFeedback("Public share link copied: " + url, false);
      } catch (_) {
        showFeedback("Share URL: " + url, false);
      }
      return;
    }

    const archiveBtn = event.target.closest("[data-archive-league-id]");
    if (archiveBtn) {
      const id = archiveBtn.getAttribute("data-archive-league-id");
      archiveBtn.disabled = true;
      const res = await window.FMCLeague.apiPost("/api/leagues/" + id + "/archive/", {});
      if (res.ok && res.data.success) {
        window.location.reload();
      } else {
        archiveBtn.disabled = false;
        showFeedback(res.data.error_message || "Could not archive league.", true);
      }
      return;
    }

    const unarchiveBtn = event.target.closest("[data-unarchive-league-id]");
    if (unarchiveBtn) {
      const id = unarchiveBtn.getAttribute("data-unarchive-league-id");
      unarchiveBtn.disabled = true;
      const res = await window.FMCLeague.apiPost("/api/leagues/" + id + "/unarchive/", {});
      if (res.ok && res.data.success) {
        window.location.reload();
      } else {
        unarchiveBtn.disabled = false;
        showFeedback(res.data.error_message || "Could not restore league.", true);
      }
      return;
    }

    const deleteBtn = event.target.closest("[data-delete-league-id]");
    if (deleteBtn) {
      const id = deleteBtn.getAttribute("data-delete-league-id");
      const name = deleteBtn.getAttribute("data-league-name") || "this league";
      if (!deleteBtn.dataset.armed) {
        deleteBtn.dataset.armed = "1";
        deleteBtn.textContent = "Confirm?";
        deleteBtn.classList.add("border-rose-400/60", "bg-rose-500/15", "text-rose-200");
        setTimeout(function () {
          if (deleteBtn.dataset.armed) {
            delete deleteBtn.dataset.armed;
            deleteBtn.textContent = "Delete";
            deleteBtn.classList.remove("border-rose-400/60", "bg-rose-500/15", "text-rose-200");
          }
        }, 3500);
        return;
      }
      deleteBtn.disabled = true;
      const res = await window.FMCLeague.apiPost("/api/leagues/" + id + "/delete/", {});
      if (res.ok && res.data.success) {
        const card = deleteBtn.closest(".league-list-card");
        if (card) card.remove();
        showFeedback('Deleted "' + name + '".', false);
        if (grid.querySelectorAll(".league-list-card").length === 0) {
          window.location.reload();
        }
      } else {
        deleteBtn.disabled = false;
        showFeedback(res.data.error_message || "Could not delete league.", true);
      }
    }
  });
})();
