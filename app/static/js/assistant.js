(() => {
  const panel = document.getElementById("chat-panel");
  if (!panel) return;
  const toggle = document.getElementById("chat-toggle");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const suggestions = document.getElementById("chat-suggestions");
  const mic = document.getElementById("chat-mic");
  const voiceToggle = document.getElementById("chat-voice");
  const history = [];
  let busy = false;

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  let recognizer = null;
  let listening = false;
  let readAloud = false;
  try { readAloud = localStorage.getItem("kalpe-voix") === "1"; } catch (e) {}

  const setOpen = (open) => {
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.classList.toggle("open", open);
    if (open) input.focus();
    else stopSpeaking();
  };

  const clean = (text) => text.replace(/\*\*(.+?)\*\*/g, "$1").replace(/^\s*[*-]\s+/gm, "• ");

  const add = (role, text) => {
    const el = document.createElement("div");
    el.className = "msg " + role;
    el.textContent = text;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  };

  const frenchVoice = () => synth.getVoices().find((v) => v.lang && v.lang.toLowerCase().startsWith("fr"));

  const speak = (text) => {
    if (!synth) return;
    synth.cancel();
    const spoken = text.replace(/•/g, "").replace(/(\d)\s(?=\d{3}\b)/g, "$1").replace(/(\d)\s?F\b/g, "$1 francs CFA");
    const u = new SpeechSynthesisUtterance(spoken);
    u.lang = "fr-FR";
    const voice = frenchVoice();
    if (voice) u.voice = voice;
    synth.speak(u);
  };

  const stopSpeaking = () => { if (synth) synth.cancel(); };

  const send = async (question, byVoice = false) => {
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
      const answer = clean(data.reponse);
      pending.textContent = answer;
      pending.classList.remove("pending");
      history.push({ role: "user", text: question }, { role: "assistant", text: data.reponse });
      if (byVoice || readAloud) speak(answer);
    } catch (err) {
      pending.textContent = err.message || "Assistant indisponible.";
      pending.className = "msg bot error";
    } finally {
      busy = false;
      input.focus();
    }
  };

  const setListening = (on) => {
    listening = on;
    mic.classList.toggle("listening", on);
    mic.setAttribute("aria-pressed", String(on));
    input.placeholder = on ? "Je vous écoute…" : "Votre question…";
  };

  if (Recognition) {
    mic.hidden = false;
    recognizer = new Recognition();
    recognizer.lang = "fr-FR";
    recognizer.interimResults = true;
    recognizer.maxAlternatives = 1;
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
        "network": "Reconnaissance vocale indisponible sans connexion internet.",
      };
      if (e.error !== "aborted") add("bot error", messages[e.error] || "Reconnaissance vocale interrompue.");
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

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  document.getElementById("chat-close").addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  suggestions.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => send(b.textContent)));
})();
