(function () {
  const toggleBtn = document.getElementById("mobile-menu-toggle");
  const mobileMenu = document.getElementById("mobile-menu");
  const openIcon = document.getElementById("mobile-menu-icon-open");
  const closeIcon = document.getElementById("mobile-menu-icon-close");

  if (!toggleBtn || !mobileMenu) return;

  toggleBtn.addEventListener("click", function () {
    const isExpanded = toggleBtn.getAttribute("aria-expanded") === "true";
    const nextExpanded = !isExpanded;
    toggleBtn.setAttribute("aria-expanded", String(nextExpanded));
    toggleBtn.setAttribute("aria-label", nextExpanded ? "Close menu" : "Open menu");
    mobileMenu.classList.toggle("hidden", !nextExpanded);
    if (openIcon && closeIcon) {
      openIcon.classList.toggle("hidden", nextExpanded);
      closeIcon.classList.toggle("hidden", !nextExpanded);
    }
  });
})();
