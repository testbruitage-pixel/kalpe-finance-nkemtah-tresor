(() => {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const format = (n) => Math.round(n).toLocaleString("fr-FR");
  document.querySelectorAll("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count);
    const suffix = el.dataset.suffix || "";
    if (!Number.isFinite(target) || reduced) return;
    const start = performance.now();
    const duration = 900;
    const step = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = format(target * eased) + suffix;
      if (t < 1) requestAnimationFrame(step);
    };
    el.textContent = format(0) + suffix;
    requestAnimationFrame(step);
  });

  const progress = document.getElementById("nav-progress");
  const startProgress = () => { if (progress) progress.classList.add("run"); };
  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[href]");
    if (!link || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || link.target || url.pathname.endsWith(".csv") || url.hash) return;
    startProgress();
  });
  document.addEventListener("submit", (e) => {
    if (!e.target.closest("#chat-form")) startProgress();
  });
  window.addEventListener("pageshow", () => progress && progress.classList.remove("run"));

  document.querySelectorAll("[data-open-chat]").forEach((button) => button.addEventListener("click", () => {
    const toggle = document.getElementById("chat-toggle");
    if (toggle && toggle.getAttribute("aria-expanded") !== "true") toggle.click();
  }));

  document.querySelectorAll(".bar i, .conf-bar i").forEach((bar) => {
    if (reduced) return;
    const width = bar.style.width;
    bar.style.width = "0";
    requestAnimationFrame(() => requestAnimationFrame(() => { bar.style.width = width; }));
  });
})();
