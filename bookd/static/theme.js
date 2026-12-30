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
