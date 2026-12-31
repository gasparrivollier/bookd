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
