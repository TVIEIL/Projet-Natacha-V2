import json
import os
import urllib.request
from pathlib import Path
from flask import Blueprint, jsonify, request, send_from_directory

bp = Blueprint("pendu_natacha", __name__)
MODULE_DIR = Path(__file__).resolve().parent

LLM_URL = os.environ.get("NATACHA_LLM_URL", "http://127.0.0.1:8080/v1/chat/completions")
LLM_MODEL = os.environ.get("NATACHA_LLM_MODEL", "natacha")
LLM_TIMEOUT = float(os.environ.get("NATACHA_LLM_TIMEOUT", "3.0"))

@bp.route("/")
def index():
    return send_from_directory(MODULE_DIR, "index.html")

def _fallback_reply(data: dict) -> str:
    mode = data.get("mode", "hint")
    pattern = data.get("pattern", "")
    wrong = data.get("wrong", [])
    errors_left = data.get("errors_left", 6)
    if mode == "verdict":
        if data.get("won"):
            return "Pas mal, tu as sauvé le mot avant la rupture de câble. On rejoue ?"
        return "La potence a gagné cette manche ; ton clavier a manqué de doigté."
    if wrong:
        last_two = " ou ".join(wrong[-2:])
        return f"Reste {errors_left} essais — évite de retenter {last_two} sur « {pattern} »."
    return f"Reste {errors_left} essais — commence par une voyelle fréquente sur « {pattern} »."

def _ask_llm(data: dict) -> str | None:
    if os.environ.get("NATACHA_PENDU_LLM", "1") != "1":
        return None
    prompt = (
        f"Thème={data.get('theme','')} ; Mot={data.get('pattern','')} ; "
        f"Erreurs={data.get('wrong',[])} ; Essais_restants={data.get('errors_left',6)} ; "
        f"Mode={data.get('mode','hint')}."
    )
    payload = {
        "model": LLM_MODEL,
        "max_tokens": 60,
        "temperature": 0.6,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Tu es Natacha, pince-sans-rire et technique. Réponds en UNE phrase courte "
                    "en français. Donne un indice malin ou un verdict. NE JAMAIS révéler le mot."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    try:
        req = urllib.request.Request(
            LLM_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"].strip()
        return content or None
    except Exception:
        return None

@bp.route("/api/indice", methods=["POST"])
def indice():
    data = request.get_json(force=True) or {}
    reply = _ask_llm(data) or _fallback_reply(data)
    return jsonify({"reply": reply})
