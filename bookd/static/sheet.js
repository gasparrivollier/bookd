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
    var i = items.indexOf(document.activeElement);
    var next = e.shiftKey ? (i <= 0 ? items.length - 1 : i - 1) : (i + 1) % items.length;
    e.preventDefault();
    items[next].focus();
  });
})();
