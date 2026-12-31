// htmx 2 does not swap 4xx/5xx by default, so a refused action (a second late review, the last
// admin leaving, the catalog being down) would look like a dead button. Swap the error page in.
document.addEventListener("DOMContentLoaded", () => {
  if (window.htmx) {
    htmx.config.responseHandling = [
      { code: "204", swap: false },
      { code: "[23]..", swap: true },
      { code: "[45]..", swap: true, error: true },
    ];
  }
});

// A request that never got an answer (no connection) would otherwise do nothing at all.
(function () {
  function clear() {
    document.querySelectorAll(".offline, .inline-error").forEach(function (n) { n.remove(); });
  }
  document.addEventListener("htmx:beforeRequest", clear);
  document.addEventListener("htmx:sendError", function (e) {
    clear();
    var note = document.createElement("p");
    note.className = "notice error offline";
    note.setAttribute("role", "alert");
    note.textContent = "Sin conexión. Revisá internet y probá de nuevo.";
    e.detail.elt.parentNode.insertBefore(note, e.detail.elt);
  });
})();
