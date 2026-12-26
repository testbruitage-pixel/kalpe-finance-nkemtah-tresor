from __future__ import annotations

import json

import httpx

from app import config

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
FALLBACK_MODELS = ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]
MAX_QUESTION = 500
MAX_TURNS = 8

SYSTEM_PROMPT = """Tu es l'assistant budgétaire de Kalpé Finance, une application qui classe les dépenses \
d'un jeune actif au Sénégal (Wave, Orange Money, banque) et prévoit le mois suivant.
Règles :
- Réponds en français, en 2 à 6 phrases ou une courte liste, sans émoji ni mise en forme Markdown (la réponse peut être lue à voix haute).
- Vouvoie toujours l'utilisateur et écris un français correct, avec tous les accents.
- Appuie-toi uniquement sur les données JSON fournies ; si une information n'y est pas, dis-le simplement.
- Les montants sont en francs CFA : écris-les comme « 12 500 F ».
- Tu peux donner des conseils d'organisation du budget (réduire une catégorie, fixer un plafond), \
mais jamais de conseil de placement, de crédit ou d'investissement.
- Ne prétends jamais avoir exécuté une action (paiement, virement, modification de plafond).
Données de l'utilisateur :
"""


class AssistantUnavailable(Exception):
    pass


def models() -> list[str]:
    preferred = config.GEMINI_MODEL
    return [preferred] + [m for m in FALLBACK_MODELS if m != preferred]


def build_payload(question: str, history: list[dict], context: dict) -> dict:
    contents = []
    for turn in history[-MAX_TURNS:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("text", ""))[:2000]
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": question}]})
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT + json.dumps(context, ensure_ascii=False)}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 700, "thinkingConfig": {"thinkingBudget": 0}},
    }


def extract_text(response: dict) -> str:
    parts = (response.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def call_gemini(payload: dict) -> str:
    if not config.GEMINI_API_KEY:
        raise AssistantUnavailable("Assistant non configuré : ajoutez GEMINI_API_KEY dans le fichier .env.")
    last_error = None
    with httpx.Client(timeout=30) as client:
        for model in models():
            try:
                r = client.post(GEMINI_URL.format(model), json=payload,
                                headers={"x-goog-api-key": config.GEMINI_API_KEY})
            except httpx.HTTPError as exc:
                last_error = exc
                continue
            if r.status_code == 200:
                text = extract_text(r.json())
                if text:
                    return text
            last_error = r.status_code
    raise AssistantUnavailable(f"Assistant momentanément indisponible ({last_error}), réessayez dans un instant.")


def ask(question: str, history: list[dict], context: dict) -> str:
    question = question.strip()[:MAX_QUESTION]
    if not question:
        raise ValueError("Question vide")
    return call_gemini(build_payload(question, history, context))
