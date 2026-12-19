import json
import os
import threading
import uuid
from pathlib import Path
from flask import Blueprint, jsonify, request, send_from_directory
import paho.mqtt.client as mqtt

bp = Blueprint("pendu_natacha", __name__)
MODULE_DIR = Path(__file__).resolve().parent

MQTT_HOST = os.getenv("NATACHA_MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("NATACHA_MQTT_PORT", "1883"))
MQTT_TIMEOUT = float(os.getenv("NATACHA_PENDU_MQTT_TIMEOUT", "6.0"))

REQ_TOPIC = "natacha/modules/pendu_natacha/llm_request"
RES_TOPIC = "natacha/modules/pendu_natacha/llm_response"

_PENDING: dict[str, dict] = {}
_LOCK = threading.Lock()
_CLIENT_LOCK = threading.Lock()
_CLIENT: mqtt.Client | None = None
_CONNECTED = False

def _on_connect(client, userdata, flags, rc, *args):
    global _CONNECTED
    _CONNECTED = (rc == 0)
    if _CONNECTED:
        client.subscribe(RES_TOPIC)

def _on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        return
    req_id = data.get("request_id")
    if not req_id:
        return
    with _LOCK:
        entry = _PENDING.get(req_id)
        if entry is not None:
            entry["response"] = data
            entry["event"].set()

def _get_mqtt() -> mqtt.Client | None:
    global _CLIENT
    if os.getenv("NATACHA_PENDU_LLM", "1") != "1":
        return None
    with _CLIENT_LOCK:
        if _CLIENT is None:
            try:
                client = mqtt.Client()
            except TypeError:
                client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
            client.on_connect = _on_connect
            client.on_message = _on_message
            try:
                client.connect_async(MQTT_HOST, MQTT_PORT, 60)
                client.loop_start()
                _CLIENT = client
            except Exception:
                return None
    return _CLIENT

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

def _ask_llm_mqtt(data: dict) -> str | None:
    client = _get_mqtt()
    if client is None:
        return None
    import time
    deadline = time.monotonic() + 1.0
    while not _CONNECTED and time.monotonic() < deadline:
        time.sleep(0.05)
    if not _CONNECTED:
        return None

    req_id = str(uuid.uuid4())
    evt = threading.Event()
    entry = {"event": evt, "response": None}
    with _LOCK:
        _PENDING[req_id] = entry

    system_prompt = (
        "Tu es Natacha, pince-sans-rire et technique. Réponds en UNE phrase courte "
        "en français. Donne un indice malin ou un verdict. NE JAMAIS révéler le mot."
    )
    user_prompt = (
        f"Thème={data.get('theme','')} ; Mot={data.get('pattern','')} ; "
        f"Erreurs={data.get('wrong',[])} ; Essais_restants={data.get('errors_left',6)} ; "
        f"Mode={data.get('mode','hint')} ; Gagné={data.get('won',False)}."
    )
    payload = {
        "request_id": req_id,
        "module_id": "pendu_natacha",
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "max_tokens": 60,
        "temperature": 0.6,
    }
    try:
        info = client.publish(REQ_TOPIC, json.dumps(payload), qos=0)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            return None
        if not evt.wait(timeout=MQTT_TIMEOUT):
            return None
        resp = entry.get("response") or {}
        for key in ("reply", "response", "text", "content"):
            val = resp.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None
    finally:
        with _LOCK:
            _PENDING.pop(req_id, None)

@bp.route("/")
def index():
    return send_from_directory(MODULE_DIR, "index.html")

@bp.route("/api/indice", methods=["POST"])
def indice():
    data = request.get_json(force=True) or {}
    reply = _ask_llm_mqtt(data) or _fallback_reply(data)
    return jsonify({"reply": reply})
