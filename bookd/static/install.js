// "Add to home screen". Chromium fires `beforeinstallprompt` once and early, so this file is loaded
// (not deferred) in <head> to catch it; iOS has no such event, so it gets a steps dialog instead.
(function () {
  var KEY = "install_banner_dismissed";
  var deferred = null;

  function standalone() {
    return window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  }
  function isIos() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  }
  function mode() {
    if (standalone()) return "none";
    if (deferred) return "prompt";
    return isIos() ? "ios" : "none";
  }
  function dismissed() {
    try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; }
  }
  function all(selector) { return Array.prototype.slice.call(document.querySelectorAll(selector)); }

  function render() {
    var m = mode();
    all("[data-install-banner]").forEach(function (el) { el.hidden = m === "none" || dismissed(); });
    all("[data-install-settings]").forEach(function (el) { el.hidden = m === "none"; });
  }

  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferred = e;
    render();
  });
  window.addEventListener("appinstalled", function () {
    deferred = null;
    render();
  });

  document.addEventListener("click", function (e) {
    var dialog = document.getElementById("install-ios");
    if (e.target.closest("[data-install-action]")) {
      if (mode() === "prompt") {
        // A deferred prompt can be used once; the browser fires a new event if it offers again.
        var offer = deferred;
        deferred = null;
        render();
        Promise.resolve(offer.prompt());
      } else if (mode() === "ios" && dialog) {
        if (dialog.showModal) dialog.showModal(); else dialog.setAttribute("open", "");
      }
    } else if (e.target.closest("[data-install-dismiss]")) {
      try { localStorage.setItem(KEY, "1"); } catch (err) {}
      render();
    } else if (e.target.closest("[data-install-close]") && dialog) {
      if (dialog.close) dialog.close(); else dialog.removeAttribute("open");
    }
  });

  document.addEventListener("DOMContentLoaded", render);
})();
