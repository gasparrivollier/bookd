// Theme choice: "light" | "dark" | "auto" (auto = follow the system, nothing stored).
(function () {
  var root = document.documentElement;
  function current() {
    var t = root.dataset.theme;
    return t === "light" || t === "dark" ? t : "auto";
  }
  function mark() {
    document.querySelectorAll("[data-theme-choice]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.themeChoice === current()));
    });
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-theme-choice]");
    if (!b) return;
    var choice = b.dataset.themeChoice;
    try {
      if (choice === "auto") { localStorage.removeItem("theme"); delete root.dataset.theme; }
      else { localStorage.setItem("theme", choice); root.dataset.theme = choice; }
    } catch (err) {}
    mark();
  });
  mark();
})();

// "Volver": go back in history when we came from this site, else follow the link.
document.addEventListener("click", function (e) {
  var a = e.target.closest("a.back");
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  if (history.length > 1 && document.referrer.indexOf(location.origin) === 0) {
    e.preventDefault();
    history.back();
  }
});

// Shelf bar: close a menu after picking an option or tapping outside; keep the labels in sync.
(function () {
  function sync(form) {
    var checked = form.querySelector('input[name="orden"]:checked');
    var label = form.querySelector("[data-sort-label]");
    if (checked && label) label.textContent = checked.parentNode.textContent.trim();
    var active = 0;
    form.querySelectorAll(".filters select").forEach(function (s) { if (s.value) active++; });
    var q = form.querySelector('input[name="q"]');
    if (q && q.value.trim()) active++;
    var fav = form.querySelector('input[name="favoritos"]');
    if (fav && fav.checked) active++;
    var badge = form.querySelector("[data-filter-badge]");
    if (badge) { badge.textContent = active; badge.hidden = active === 0; }
  }
  document.addEventListener("change", function (e) {
    var form = e.target.closest("form.shelf-bar");
    if (!form) return;
    sync(form);
    if (e.target.name === "orden") e.target.closest("details").open = false;
  });
  document.addEventListener("input", function (e) {
    var form = e.target.closest("form.shelf-bar");
    if (form) sync(form);
  });
  document.addEventListener("click", function (e) {
    document.querySelectorAll("details.more[open]").forEach(function (d) {
      if (!d.contains(e.target) || e.target.closest("a, [data-install-action], form button")) d.open = false;
    });
    document.querySelectorAll("form.shelf-bar details[open]").forEach(function (d) {
      if (!d.contains(e.target)) d.open = false;
    });
  });
  document.addEventListener("toggle", function (e) {
    if (!e.target.open || !e.target.closest("form.shelf-bar")) return;
    e.target.closest("form.shelf-bar").querySelectorAll("details[open]").forEach(function (d) {
      if (d !== e.target) d.open = false;
    });
  }, true);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") document.querySelectorAll("details.more[open]").forEach(function (d) { d.open = false; });
  });
})();
