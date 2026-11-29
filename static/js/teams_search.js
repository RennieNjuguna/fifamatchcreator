(function () {
  const searchInput = document.getElementById("teams-search-input");
  const categoryBtns = Array.from(document.querySelectorAll("[data-teams-category]"));
  const emptyState = document.getElementById("teams-empty-state");
  const genderSections = Array.from(document.querySelectorAll(".gender-section"));

  if (!searchInput || !genderSections.length) return;

  let activeCategory = "all";

  function applyFilter() {
    const query = (searchInput.value || "").trim().toLowerCase();
    let totalVisible = 0;

    genderSections.forEach((section) => {
      let sectionHasVisible = false;
      const countryGroups = Array.from(section.querySelectorAll(".country-group"));

      countryGroups.forEach((countryEl) => {
        const countryCategory = countryEl.getAttribute("data-category");
        const categoryAllowed = activeCategory === "all" || countryCategory === activeCategory;
        let countryHasVisible = false;

        const divisionGroups = Array.from(countryEl.querySelectorAll(".division-group"));
        divisionGroups.forEach((divEl) => {
          let divHasVisible = false;
          const items = Array.from(divEl.querySelectorAll(".team-pill-item"));

          items.forEach((item) => {
            const name = item.getAttribute("data-name") || "";
            const country = item.getAttribute("data-country") || "";
            const division = item.getAttribute("data-division") || "";
            const itemCat = item.getAttribute("data-category") || "";

            const matchesCategory = activeCategory === "all" || itemCat === activeCategory;
            const matchesQuery =
              !query ||
              name.includes(query) ||
              country.includes(query) ||
              division.includes(query);

            const visible = categoryAllowed && matchesCategory && matchesQuery;
            item.classList.toggle("hidden", !visible);
            if (visible) {
              divHasVisible = true;
              countryHasVisible = true;
              sectionHasVisible = true;
              totalVisible += 1;
            }
          });

          divEl.classList.toggle("hidden", !divHasVisible);
        });

        countryEl.classList.toggle("hidden", !countryHasVisible);
      });

      section.classList.toggle("hidden", !sectionHasVisible);
    });

    if (emptyState) {
      emptyState.classList.toggle("hidden", totalVisible > 0);
    }
  }

  searchInput.addEventListener("input", applyFilter);

  categoryBtns.forEach((btn) => {
    btn.addEventListener("click", function () {
      activeCategory = btn.getAttribute("data-teams-category") || "all";
      categoryBtns.forEach((b) => {
        const isActive = b === btn;
        b.classList.toggle("pill-active-gold", isActive);
        b.classList.toggle("text-slate-300", !isActive);
      });
      applyFilter();
    });
  });
})();
