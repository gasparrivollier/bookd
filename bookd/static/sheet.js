// Bottom sheets behave like dialogs: they take the focus, keep it, and close with Escape or a
// tap on the dimmed page. Closing is always their own "Cerrar" link.
(function () {
  function sheet() { return document.querySelector(".sheet"); }
  function close() {
    var link = document.querySelector(".sheet .close");
    if (link) link.click();
  }
  function takeFocus() {
    var s = sheet();
    if (!s || s.contains(document.activeElement)) return;
    s.tabIndex = -1;  // the panel itself: focusing a field would open the phone's keyboard
    s.focus({ preventScroll: true });
  }
  document.addEventListener("DOMContentLoaded", takeFocus);
  document.addEventListener("htmx:afterSettle", takeFocus);
  document.addEventListener("click", function (e) {
    if (e.target.classList.contains("dim")) close();
  });
  document.addEventListener("keydown", function (e) {
    var s = sheet();
    if (!s) return;
    if (e.key === "Escape") { close(); return; }
    if (e.key !== "Tab") return;
    var items = Array.prototype.filter.call(
      s.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea"),
      function (el) { return !el.disabled && el.getClientRects().length; });
    if (!items.length) return;
    // Only step in at the edges: in between, the browser knows best (a radio group is one stop).
    var from = document.activeElement, first = items[0], last = items[items.length - 1];
    var edge = e.shiftKey ? from === first : from === last;
    if (!edge && from !== s && s.contains(from)) return;
    e.preventDefault();
    (e.shiftKey ? last : first).focus();
  });
})();
