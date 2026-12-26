(() => {
  const panel = document.getElementById("chat-panel");
  if (!panel) return;
  const toggle = document.getElementById("chat-toggle");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const suggestions = document.getElementById("chat-suggestions");
  const history = [];
  let busy = false;

  const setOpen = (open) => {
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.classList.toggle("open", open);
    if (open) input.focus();
  };

  const add = (role, text) => {
    const el = document.createElement("div");
    el.className = "msg " + role;
    el.textContent = text;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  };

  const send = async (question) => {
    question = question.trim();
    if (!question || busy) return;
    busy = true;
    suggestions.hidden = true;
    add("user", question);
    input.value = "";
    const pending = add("bot pending", "…");
    try {
      const r = await fetch("/api/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, historique: history, csrf: panel.dataset.csrf }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Erreur " + r.status);
      pending.textContent = data.reponse;
      pending.classList.remove("pending");
      history.push({ role: "user", text: question }, { role: "assistant", text: data.reponse });
    } catch (err) {
      pending.textContent = err.message || "Assistant indisponible.";
      pending.className = "msg bot error";
    } finally {
      busy = false;
      input.focus();
    }
  };

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  document.getElementById("chat-close").addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  suggestions.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => send(b.textContent)));
})();
