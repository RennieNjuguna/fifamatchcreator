(function () {
  const countdownEl = document.getElementById("motw-countdown");
  if (!countdownEl) return;

  const targetIso = countdownEl.getAttribute("data-target-iso");
  if (!targetIso) return;

  const targetMs = new Date(targetIso).getTime();

  function tick() {
    const diff = Math.max(0, Math.floor((targetMs - Date.now()) / 1000));
    const days = Math.floor(diff / 86400);
    const hours = Math.floor((diff % 86400) / 3600);
    const mins = Math.floor((diff % 3600) / 60);
    const secs = diff % 60;
    countdownEl.textContent = days + "d " + hours + "h " + mins + "m " + secs + "s";
  }

  tick();
  setInterval(tick, 1000);
})();
