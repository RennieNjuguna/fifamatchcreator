(function (window) {
  const STAR_PATH =
    "M10 1l2.39 4.84 5.34.78-3.86 3.76.91 5.32L10 13.27l-4.78 2.51.91-5.32L2.27 6.62l5.34-.78z";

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

  function getStarStates(val) {
    const states = [];
    for (let i = 1; i <= 5; i += 1) {
      if (val >= i) states.push("full");
      else if (val >= i - 0.5) states.push("half");
      else states.push("empty");
    }
    return states;
  }

  function createStarSvg(fillState, uid, sizeClass, hoverPreview) {
    const filledColor = hoverPreview ? "#60a5fa" : "#edb607";
    const emptyColor = "rgba(255,255,255,0.15)";
    if (fillState === "half") {
      const gradId = "lgrad-" + uid;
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

  function renderStarRating(strengthStr, uidPrefix, sizeClass) {
    const val = parseFloat(strengthStr) || 0;
    const states = getStarStates(val);
    const svgs = states
      .map(function (st, idx) {
        return createStarSvg(st, uidPrefix + "-" + idx, sizeClass || "w-3.5 h-3.5", false);
      })
      .join("");
    return (
      '<span class="inline-flex items-center gap-0.5" title="' +
      escapeHtml(strengthStr) +
      ' / 5.0 stars">' +
      svgs +
      '<span class="ml-1 text-[11px] font-mono font-semibold text-cyan-200 tabular-nums">' +
      escapeHtml(strengthStr) +
      "</span></span>"
    );
  }

  function renderTeamCrest(team, sizeClass) {
    const cls = sizeClass || "w-10 h-10";
    if (team.logo) {
      return (
        '<img src="' +
        escapeHtml(team.logo) +
        '" alt="' +
        escapeHtml(team.name) +
        '" class="' +
        cls +
        ' object-contain shrink-0 drop-shadow-[0_4px_10px_rgba(0,0,0,0.45)]" onerror="this.classList.add(\'hidden\'); this.nextElementSibling.classList.remove(\'hidden\');">' +
        '<div class="hidden ' +
        cls +
        ' rounded-full bg-gradient-to-br from-[#082254] to-[#020b1f] border border-cyan-400/30 flex items-center justify-center text-white text-xs font-bold shrink-0">' +
        escapeHtml(team.initials) +
        "</div>"
      );
    }
    return (
      '<div class="' +
      cls +
      ' rounded-full bg-gradient-to-br from-[#082254] to-[#020b1f] border border-cyan-400/30 flex items-center justify-center text-white text-xs font-bold shrink-0">' +
      escapeHtml(team.initials) +
      "</div>"
    );
  }

  function setPillActive(buttons, attr, selectedValue) {
    buttons.forEach(function (btn) {
      const isSelected = btn.getAttribute(attr) === selectedValue;
      btn.setAttribute("aria-checked", String(isSelected));
      if (isSelected) {
        btn.classList.add("pill-active-gold", "font-semibold");
        btn.classList.remove("text-slate-300", "hover:text-white");
      } else {
        btn.classList.remove("pill-active-gold", "font-semibold");
        btn.classList.add("text-slate-300", "hover:text-white");
      }
    });
  }

  function initStarRangePickers(opts) {
    const minPicker = opts.minPicker;
    const maxPicker = opts.maxPicker;
    const minReadout = opts.minReadout;
    const maxReadout = opts.maxReadout;
    const state = {
      minStrength: parseFloat(opts.initialMin || "0.5") || 0.5,
      maxStrength: parseFloat(opts.initialMax || "5.0") || 5.0,
    };

    function renderOne(container, currentValue, prefix) {
      if (!container) return;
      const states = getStarStates(currentValue);
      let html = "";
      for (let i = 1; i <= 5; i += 1) {
        const leftVal = (i - 0.5).toFixed(1);
        const rightVal = i.toFixed(1);
        html +=
          '<div class="relative inline-block w-7 h-7">' +
          createStarSvg(states[i - 1], prefix + "-" + i, "w-7 h-7", false) +
          '<button type="button" role="radio" data-star-val="' +
          leftVal +
          '" aria-label="' +
          leftVal +
          ' stars" aria-checked="' +
          (Number(currentValue).toFixed(1) === leftVal) +
          '" class="absolute inset-y-0 left-0 w-1/2 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-l"></button>' +
          '<button type="button" role="radio" data-star-val="' +
          rightVal +
          '" aria-label="' +
          rightVal +
          ' stars" aria-checked="' +
          (Number(currentValue).toFixed(1) === rightVal) +
          '" class="absolute inset-y-0 right-0 w-1/2 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-secondary rounded-r"></button>' +
          "</div>";
      }
      container.innerHTML = html;
    }

    function syncReadouts() {
      if (minReadout) minReadout.textContent = state.minStrength.toFixed(1);
      if (maxReadout) maxReadout.textContent = state.maxStrength.toFixed(1);
      renderOne(minPicker, state.minStrength, "l-min");
      renderOne(maxPicker, state.maxStrength, "l-max");
    }

    function bind(container, kind) {
      if (!container) return;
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
        syncReadouts();
        if (typeof opts.onChange === "function") {
          opts.onChange(state.minStrength.toFixed(1), state.maxStrength.toFixed(1));
        }
      });
    }

    syncReadouts();
    bind(minPicker, "min");
    bind(maxPicker, "max");

    return {
      getRange: function () {
        return {
          minStrength: state.minStrength.toFixed(1),
          maxStrength: state.maxStrength.toFixed(1),
        };
      },
      setRange: function (minVal, maxVal) {
        state.minStrength = parseFloat(minVal) || 0.5;
        state.maxStrength = parseFloat(maxVal) || 5.0;
        syncReadouts();
      },
    };
  }

  async function apiPost(url, bodyObj) {
    const resp = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
      },
      body: JSON.stringify(bodyObj || {}),
    });
    const data = await resp.json();
    return { ok: resp.ok, status: resp.status, data: data };
  }

  async function refreshFilterDropdowns(gender, teamType, countrySelect, divisionSelect, preserveCountry) {
    const selectedCountry = preserveCountry && countrySelect ? countrySelect.value : "";
    const qs = new URLSearchParams({
      gender: gender,
      team_type: teamType,
      country: selectedCountry,
    });
    try {
      const resp = await fetch("/api/filters/?" + qs.toString(), { credentials: "same-origin" });
      if (!resp.ok) return;
      const data = await resp.json();
      if (countrySelect) {
        const countries = data.countries || [];
        let countryHtml = '<option value="" class="bg-slate-950">All countries</option>';
        countries.forEach(function (c) {
          const sel = c === selectedCountry ? " selected" : "";
          countryHtml +=
            '<option value="' + escapeHtml(c) + '" class="bg-slate-950"' + sel + ">" + escapeHtml(c) + "</option>";
        });
        countrySelect.innerHTML = countryHtml;
      }
      if (divisionSelect) {
        const divisions = data.divisions || [];
        let divHtml = '<option value="" class="bg-slate-950">All divisions</option>';
        divisions.forEach(function (d) {
          const sel = data.auto_division && d === data.auto_division ? " selected" : "";
          divHtml +=
            '<option value="' + escapeHtml(d) + '" class="bg-slate-950"' + sel + ">" + escapeHtml(d) + "</option>";
        });
        divisionSelect.innerHTML = divHtml;
        divisionSelect.disabled = Boolean(data.division_disabled);
      }
    } catch (_) {
      // Ignore transient network hiccup
    }
  }

  window.FMCLeague = {
    getCsrfToken: getCsrfToken,
    escapeHtml: escapeHtml,
    renderStarRating: renderStarRating,
    renderTeamCrest: renderTeamCrest,
    setPillActive: setPillActive,
    initStarRangePickers: initStarRangePickers,
    apiPost: apiPost,
    refreshFilterDropdowns: refreshFilterDropdowns,
  };
})(window);
