(() => {
  const panel = document.getElementById("chat-panel");
  if (!panel) return;
  const toggle = document.getElementById("chat-toggle");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const sendButton = form.querySelector("button[type=submit]");
  const suggestions = document.getElementById("chat-suggestions");
  const mic = document.getElementById("chat-mic");
  const voiceToggle = document.getElementById("chat-voice");
  const csrf = panel.dataset.csrf;
  const STORE = "kalpe-chat";

  const TOOL_LABELS = {
    chercher_transactions: "Recherche dans vos transactions",
    statistiques: "Calcul des totaux",
    proposer_ajout: "Préparation de l'ajout",
    proposer_modification: "Préparation de la modification",
    proposer_suppression: "Préparation de la suppression",
    proposer_plafond: "Préparation du plafond",
  };
  const ACTION_TITLES = { ajout: "Ajout", modification: "Modification", suppression: "Suppression", plafond: "Plafond" };

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  let state = { open: false, history: [], items: [] };
  let busy = false;
  let readAloud = false;
  let listening = false;

  const load = (key, fallback) => {
    try { return JSON.parse(sessionStorage.getItem(key)) ?? fallback; } catch (e) { return fallback; }
  };
  const save = () => {
    try { sessionStorage.setItem(STORE, JSON.stringify(state)); } catch (e) {}
  };
  try { readAloud = localStorage.getItem("kalpe-voix") === "1"; } catch (e) {}

  const scrollDown = () => { log.scrollTop = log.scrollHeight; };

  const bubble = (role, text, extraClass = "") => {
    const el = document.createElement("div");
    el.className = `msg ${role} ${extraClass}`.trim();
    el.textContent = text;
    log.appendChild(el);
    scrollDown();
    return el;
  };

  const actionCard = (item) => {
    const card = document.createElement("div");
    card.className = `action-card ${item.type} ${item.status || "en_attente"}`;
    const title = document.createElement("div");
    title.className = "action-title";
    title.textContent = ACTION_TITLES[item.type] || "Action";
    const body = document.createElement("p");
    body.textContent = item.resume;
    card.append(title, body);
    const foot = document.createElement("div");
    foot.className = "action-foot";
    card.appendChild(foot);
    const renderFoot = () => {
      foot.replaceChildren();
      card.className = `action-card ${item.type} ${item.status || "en_attente"}`;
      if (!item.status || item.status === "en_attente") {
        const yes = document.createElement("button");
        yes.type = "button";
        yes.className = "btn-confirm";
        yes.textContent = "Confirmer";
        const no = document.createElement("button");
        no.type = "button";
        no.className = "btn-cancel";
        no.textContent = "Annuler";
        yes.addEventListener("click", () => decide(item, "confirmer", renderFoot, yes, no));
        no.addEventListener("click", () => decide(item, "annuler", renderFoot, yes, no));
        foot.append(yes, no);
      } else {
        const note = document.createElement("span");
        note.className = "action-note";
        note.textContent = item.message || (item.status === "confirmee" ? "Fait." : "Annulé.");
        foot.appendChild(note);
      }
    };
    renderFoot();
    log.appendChild(card);
    scrollDown();
    return card;
  };

  const decide = async (item, decision, renderFoot, ...buttons) => {
    buttons.forEach((b) => { b.disabled = true; });
    try {
      const r = await fetch(`/api/assistant/actions/${item.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, csrf }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Erreur " + r.status);
      item.status = data.statut;
      item.message = data.message;
      state.history.push({ role: "assistant", text: `(${data.message})` });
      save();
      renderFoot();
      if (data.statut === "confirmee") {
        if (readAloud) speak(data.message);
        setTimeout(() => location.reload(), 900);
      }
    } catch (err) {
      buttons.forEach((b) => { b.disabled = false; });
      bubble("bot", err.message || "Action impossible.", "error");
    }
  };

  const render = () => {
    log.querySelectorAll(".restored").forEach((n) => n.remove());
    state.items.forEach((item) => {
      if (item.kind === "action") actionCard(item);
      else bubble(item.role, item.text, item.error ? "error" : "");
      log.lastElementChild.classList.add("restored");
    });
    suggestions.hidden = state.items.length > 0;
  };

  const setOpen = (open) => {
    state.open = open;
    save();
    toggle.setAttribute("aria-expanded", String(open));
    toggle.classList.toggle("open", open);
    panel.classList.toggle("is-open", open);
    if (open) {
      panel.hidden = false;
      requestAnimationFrame(() => panel.classList.add("visible"));
      setTimeout(() => input.focus(), 150);
    } else {
      panel.classList.remove("visible");
      setTimeout(() => { if (!state.open) panel.hidden = true; }, 220);
      stopSpeaking();
    }
  };

  const clean = (text) => text.replace(/\*\*(.+?)\*\*/g, "$1").replace(/^\s*\*\s+/gm, "- ").replace(/(\d) (?=\d{3}\b)/g, "$1 ").replace(/(\d) F\b/g, "$1 F");

  const speak = (text) => {
    if (!synth) return;
    synth.cancel();
    const spoken = text.replace(/(\d)\s(?=\d{3}\b)/g, "$1").replace(/(\d)\s?F\b/g, "$1 francs CFA").replace(/^- /gm, "");
    const u = new SpeechSynthesisUtterance(spoken);
    u.lang = "fr-FR";
    const voice = synth.getVoices().find((v) => v.lang && v.lang.toLowerCase().startsWith("fr"));
    if (voice) u.voice = voice;
    synth.speak(u);
  };
  const stopSpeaking = () => { if (synth) synth.cancel(); };

  const send = async (question, byVoice = false) => {
    question = question.trim();
    if (!question || busy) return;
    busy = true;
    sendButton.disabled = true;
    suggestions.hidden = true;
    bubble("user", question);
    state.items.push({ role: "user", text: question });
    input.value = "";
    const answer = bubble("bot", "", "pending");
    answer.innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
    let text = "";
    let failed = false;
    const newItems = [];
    const newCards = [];
    const status = document.createElement("div");
    status.className = "tool-status";
    try {
      const r = await fetch("/api/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, historique: state.history, csrf }),
      });
      if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        throw new Error(typeof data.detail === "string" ? data.detail : "Erreur " + r.status);
      }
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, cut).trim();
          buffer = buffer.slice(cut + 1);
          if (!line) continue;
          const event = JSON.parse(line);
          if (event.t === "texte") {
            text += event.v;
            answer.classList.remove("pending");
            answer.textContent = clean(text);
            status.remove();
            scrollDown();
          } else if (event.t === "outil") {
            status.textContent = (TOOL_LABELS[event.v] || "Analyse") + "…";
            if (!status.isConnected) answer.before(status);
            scrollDown();
          } else if (event.t === "action") {
            const item = { kind: "action", id: event.id, type: event.type, resume: event.resume };
            newItems.push(item);
            newCards.push(actionCard(item));
          } else if (event.t === "erreur") {
            failed = true;
            text = event.v;
          }
        }
      }
      if (failed) throw new Error(text);
      if (!text) text = "Je n'ai pas de réponse, reformulez votre question.";
      answer.classList.remove("pending");
      answer.textContent = clean(text);
      log.appendChild(answer);
      newCards.forEach((card) => log.appendChild(card));
      state.history.push({ role: "user", text: question }, { role: "assistant", text });
      state.items.push({ role: "bot", text: clean(text) }, ...newItems);
      if (byVoice || readAloud) speak(clean(text));
    } catch (err) {
      answer.className = "msg bot error";
      answer.textContent = err.message || "Assistant indisponible.";
      state.items.push({ role: "bot", text: answer.textContent, error: true }, ...newItems);
    } finally {
      status.remove();
      state.history = state.history.slice(-20);
      state.items = state.items.slice(-40);
      save();
      busy = false;
      sendButton.disabled = false;
      scrollDown();
      input.focus();
    }
  };

  const setListening = (on) => {
    listening = on;
    mic.classList.toggle("listening", on);
    mic.setAttribute("aria-pressed", String(on));
    input.placeholder = on ? "Je vous écoute…" : "Écrivez ou dictez votre question…";
  };

  if (Recognition) {
    mic.hidden = false;
    const recognizer = new Recognition();
    recognizer.lang = "fr-FR";
    recognizer.interimResults = true;
    let finalText = "";
    recognizer.onstart = () => { finalText = ""; setListening(true); };
    recognizer.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) finalText += e.results[i][0].transcript;
        else interim += e.results[i][0].transcript;
      }
      input.value = (finalText + interim).trim();
    };
    recognizer.onerror = (e) => {
      setListening(false);
      const messages = {
        "not-allowed": "Micro refusé : autorisez le micro pour ce site dans le navigateur.",
        "no-speech": "Je n'ai rien entendu, réessayez.",
        network: "Reconnaissance vocale indisponible sans connexion internet.",
      };
      if (e.error !== "aborted") bubble("bot", messages[e.error] || "Reconnaissance vocale interrompue.", "error");
    };
    recognizer.onend = () => {
      setListening(false);
      if (finalText.trim()) send(finalText, true);
    };
    mic.addEventListener("click", () => {
      if (listening) { recognizer.stop(); return; }
      stopSpeaking();
      try { recognizer.start(); } catch (e) {}
    });
  }

  if (synth) {
    voiceToggle.hidden = false;
    const renderVoice = () => {
      voiceToggle.setAttribute("aria-pressed", String(readAloud));
      voiceToggle.classList.toggle("on", readAloud);
      voiceToggle.title = readAloud ? "Lecture à voix haute activée" : "Lire les réponses à voix haute";
    };
    renderVoice();
    voiceToggle.addEventListener("click", () => {
      readAloud = !readAloud;
      if (!readAloud) stopSpeaking();
      try { localStorage.setItem("kalpe-voix", readAloud ? "1" : "0"); } catch (e) {}
      renderVoice();
    });
    synth.getVoices();
  }

  document.getElementById("chat-reset").addEventListener("click", () => {
    state = { open: true, history: [], items: [] };
    save();
    log.querySelectorAll(".restored, .msg:not(.welcome), .action-card, .tool-status").forEach((n) => n.remove());
    suggestions.hidden = false;
    input.focus();
  });

  state = { ...state, ...load(STORE, {}) };
  render();
  log.style.scrollBehavior = "auto";
  scrollDown();
  requestAnimationFrame(() => { scrollDown(); log.style.scrollBehavior = ""; });
  if (state.open) {
    panel.hidden = false;
    panel.classList.add("is-open", "visible", "no-anim");
    toggle.classList.add("open");
    toggle.setAttribute("aria-expanded", "true");
    requestAnimationFrame(() => requestAnimationFrame(() => panel.classList.remove("no-anim")));
  }

  toggle.addEventListener("click", () => setOpen(!state.open));
  document.getElementById("chat-close").addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.open) setOpen(false); });
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  suggestions.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => send(b.textContent)));
})();
