import json
import os
import random
import re
import threading
import uuid
import paho.mqtt.client as mqtt

COLS = list(range(1, 11))
ROWS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]

FLEET_CONFIG = [
    ("Porte-avions", 5),
    ("Croiseur", 4),
    ("Contre-torpilleur", 3),
    ("Sous-marin", 3),
    ("Torpilleur", 2),
]


class Ship:
    def __init__(self, name: str, size: int, coords: list[str]):
        self.name = name
        self.size = size
        self.coords = set(coords)
        self.hits = set()

    @property
    def is_sunk(self) -> bool:
        return self.hits == self.coords

    def register_hit(self, coord: str) -> bool:
        if coord in self.coords:
            self.hits.add(coord)
            return True
        return False


class Board:
    def __init__(self):
        self.ships: list[Ship] = []
        self.shots: dict[str, str] = {}  # coord -> "0" (eau), "1" (touché), "X" (coulé)
        self._place_fleet_randomly()

    def _place_fleet_randomly(self):
        occupied = set()
        for name, size in FLEET_CONFIG:
            placed = False
            while not placed:
                horizontal = random.choice([True, False])
                if horizontal:
                    r = random.randint(0, 9)
                    c = random.randint(0, 10 - size)
                    coords = [f"{ROWS[r]}{c + i + 1}" for i in range(size)]
                else:
                    r = random.randint(0, 10 - size)
                    c = random.randint(0, 9)
                    coords = [f"{ROWS[r + i]}{c + 1}" for i in range(size)]

                if not any(pos in occupied for pos in coords):
                    self.ships.append(Ship(name, size, coords))
                    occupied.update(coords)
                    placed = True

    def receive_shot(self, coord: str) -> dict:
        coord = coord.upper().strip()
        if coord in self.shots:
            return {"valid": False, "error": f"La case {coord} a déjà été jouée."}

        for ship in self.ships:
            if ship.register_hit(coord):
                if ship.is_sunk:
                    for c in ship.coords:
                        self.shots[c] = "X"
                    return {
                        "valid": True,
                        "result": "sunk",
                        "ship": ship.name,
                        "coord": coord,
                    }
                self.shots[coord] = "1"
                return {
                    "valid": True,
                    "result": "hit",
                    "ship": ship.name,
                    "coord": coord,
                }

        self.shots[coord] = "0"
        return {"valid": True, "result": "miss", "ship": None, "coord": coord}

    def all_sunk(self) -> bool:
        return all(ship.is_sunk for ship in self.ships)

    def remaining_ships_summary(self, reveal_positions: bool = False) -> str:
        parts = []
        for s in self.ships:
            if not s.is_sunk:
                if reveal_positions and s.hits:
                    parts.append(f"{s.name}({s.size} - touché en {','.join(sorted(s.hits))})")
                else:
                    parts.append(f"{s.name}({s.size})")
        return ", ".join(parts) if parts else "Aucun"

    def render_ascii_grid(self) -> str:
        """Grille espacée pour éviter la fusion des tokens '?' par le LLM."""
        lines = ["    1 2 3 4 5 6 7 8 9 10"]
        for r in ROWS:
            row_cells = [self.shots.get(f"{r}{c}", "?") for c in COLS]
            lines.append(f"{r} | " + " ".join(row_cells))
        return "\n".join(lines)

    def to_dict(self, reveal_ships: bool = False) -> dict:
        """Sérialisation pour le front-end du dashboard."""
        ship_cells = []
        if reveal_ships:
            for s in self.ships:
                ship_cells.extend(list(s.coords))
        return {
            "shots": self.shots,
            "ships": ship_cells if reveal_ships else [],
            "remaining": [s.name for s in self.ships if not s.is_sunk],
        }


class BattleshipGame:
    def __init__(self, mqtt_host: str | None = None, mqtt_port: int | None = None):
        self.mqtt_host = mqtt_host or os.getenv("NATACHA_MQTT_HOST", "127.0.0.1")
        self.mqtt_port = mqtt_port or int(os.getenv("NATACHA_MQTT_PORT", "1883"))
        self.module_id = "bataille_navale"
        self.req_topic = f"natacha/modules/{self.module_id}/llm_request"
        self.res_topic = f"natacha/modules/{self.module_id}/llm_response"

        self._lock = threading.RLock()
        self._pending: dict[str, dict] = {}
        self._pending_lock = threading.Lock()
        self._init_mqtt()
        self.reset()

    def _init_mqtt(self):
        if hasattr(mqtt, "CallbackAPIVersion"):
            self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        else:
            self.mqtt_client = mqtt.Client()

        self.mqtt_client.on_connect = self._on_connect
        self.mqtt_client.on_message = self._on_message
        self.mqtt_client.connect_async(self.mqtt_host, self.mqtt_port, 60)
        self.mqtt_client.loop_start()

    def _on_connect(self, client, userdata, flags, rc, *args):
        client.subscribe(self.res_topic)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
            req_id = data.get("request_id")
            if not req_id:
                return
            with self._pending_lock:
                entry = self._pending.get(req_id)
                if entry is not None:
                    entry["response"] = data
                    entry["event"].set()
        except Exception as e:
            print(f"[Bataille Navale] Erreur réception MQTT : {e}", flush=True)

    def _call_llm_via_mqtt(
        self,
        system_prompt: str,
        user_prompt: str,
        timeout: int = 60,
        max_tokens: int = 90,
    ) -> str:
        req_id = str(uuid.uuid4())
        evt = threading.Event()
        with self._pending_lock:
            self._pending[req_id] = {"event": evt, "response": None}

        payload = {
            "request_id": req_id,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": 0.3,
            "max_tokens": max_tokens,
            "json_mode": True,
        }

        try:
            info = self.mqtt_client.publish(self.req_topic, json.dumps(payload))
            if getattr(info, "rc", mqtt.MQTT_ERR_SUCCESS) != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"Échec publication MQTT (rc={info.rc})")

            if not evt.wait(timeout):
                raise TimeoutError("Le cerveau n'a pas répondu à temps via MQTT.")

            with self._pending_lock:
                resp = self._pending.get(req_id, {}).get("response")
            if not resp:
                raise RuntimeError("Réponse MQTT vide.")
            if not resp.get("ok"):
                raise RuntimeError(resp.get("error", "Erreur inconnue du cerveau"))
            return resp["content"]
        finally:
            with self._pending_lock:
                self._pending.pop(req_id, None)

    def _ask_natacha_move(self, last_player_action: str) -> dict:
        system_prompt = (
            "Tu es Natacha, IA joueuse à la Bataille Navale. "
            "Si tu vois des '1', vise une case '?' adjacente. "
            "Interdit : 0, 1 ou X. Réponds UNIQUEMENT en JSON compact."
        )

        error_feedback = ""
        max_attempts = 2
        for attempt in range(max_attempts):
            prompt = self._build_memory_prompt(last_player_action, error_feedback)
            try:
                raw_content = self._call_llm_via_mqtt(system_prompt, prompt)
                match = re.search(r"\{.*\}", raw_content, re.DOTALL)
                data = json.loads(match.group(0) if match else raw_content)

                tir = str(data.get("tir", "")).upper().strip()
                if not self._is_valid_coord(tir):
                    error_feedback = f"'{tir}' invalide (A1-J10)."
                    continue
                if tir in self.player_board.shots:
                    error_feedback = f"{tir} déjà jouée."
                    continue

                notes = str(data.get("notes_memoire", self.natacha_notes)).strip()[:120]
                comment = str(data.get("commentaire", f"Je tente {tir} !")).strip()[:120]
                return {
                    "tir": tir,
                    "notes_memoire": notes or self.natacha_notes,
                    "commentaire": comment or f"Je tente {tir} !",
                    "fallback": False,
                }
            except Exception as e:
                print(
                    f"[Bataille Navale] Tentative LLM {attempt + 1}/{max_attempts} échouée : {e}",
                    flush=True,
                )
                error_feedback = "JSON invalide. Réponds uniquement avec {\"tir\":\"A1\",\"notes_memoire\":\"...\",\"commentaire\":\"...\"}."

        all_coords = [f"{r}{c}" for r in ROWS for c in COLS]
        free_coords = [c for c in all_coords if c not in self.player_board.shots]
        fallback_shot = random.choice(free_coords)
        return {
            "tir": fallback_shot,
            "notes_memoire": self.natacha_notes,
            "commentaire": f"J'hésite... allez, je tente {fallback_shot} au feeling !",
            "fallback": True,
        }

    def reset(self):
        with self._lock:
            self.player_board = Board()
            self.natacha_board = Board()
            self.turn = 0
            self.winner = None
            self.history = []
            self.last_comment = "Prêt à couler ? À toi de tirer en premier !"
            self.natacha_notes = "Début de partie. Aucune cible."

    @staticmethod
    def _is_valid_coord(coord: str) -> bool:
        return bool(re.match(r"^[A-J](10|[1-9])$", str(coord).upper().strip()))

    def _build_memory_prompt(self, last_player_action: str, error_feedback: str = "") -> str:
        grille_attaque = self.player_board.render_ascii_grid()
        flotte_thierry = self.player_board.remaining_ships_summary(reveal_positions=False)
        historique_recent = " | ".join(self.history[-4:]) if self.history else "Aucun"

        prompt = (
            f"Tour {self.turn} | Dernier tir Thierry : {last_player_action}\n"
            f"Grille (?=inconnu, 0=eau, 1=touché, X=coulé) :\n{grille_attaque}\n"
            f"Cibles Thierry : {flotte_thierry}\n"
            f"Récents : {historique_recent}\n"
            f"Note : {self.natacha_notes[:100]}\n"
        )
        if error_feedback:
            prompt += f"Correction : {error_feedback}\n"

        prompt += (
            'JSON strict (notes <= 8 mots, commentaire <= 12 mots) : '
            '{"tir":"E5","notes_memoire":"...","commentaire":"..."}'
        )
        return prompt

    def play_turn(self, player_coord: str) -> dict:
        with self._lock:
            if self.winner:
                return {"valid": False, "error": f"Partie terminée (vainqueur : {self.winner})."}

            player_coord = player_coord.upper().strip()
            if not self._is_valid_coord(player_coord):
                return {"valid": False, "error": "Coordonnée invalide."}

            # 1. Tir du joueur sur la grille de Natacha
            p_res = self.natacha_board.receive_shot(player_coord)
            if not p_res["valid"]:
                return p_res

            self.turn += 1
            p_label = self._format_result_label(p_res)

            if self.natacha_board.all_sunk():
                self.winner = "Thierry"
                self.history.append(f"T{self.turn}: Thierry -> {player_coord} ({p_label}) | VICTOIRE THIERRY")
                self.last_comment = "Bien joué ! Tu as coulé toute ma flotte... revanche ?"
                return self.get_state(player_shot=p_res, natacha_shot=None)

            # 2. Riposte de Natacha (appel LLM + arbitre)
            llm_decision = self._ask_natacha_move(f"{player_coord} ({p_label})")
            n_res = self.player_board.receive_shot(llm_decision["tir"])
            n_label = self._format_result_label(n_res)

            self.natacha_notes = llm_decision["notes_memoire"]
            self.last_comment = llm_decision["commentaire"]
            self.mqtt_client.publish("natacha/reponse", self.last_comment)
            self.history.append(
                f"T{self.turn}: Thierry -> {player_coord} ({p_label}) | Natacha -> {llm_decision['tir']} ({n_label})"
            )

            if self.player_board.all_sunk():
                self.winner = "Natacha"
                self.last_comment = "Et voilà, toute ta flotte est au fond de l'eau !"

            return self.get_state(player_shot=p_res, natacha_shot=n_res)

    @staticmethod
    def _format_result_label(res: dict) -> str:
        if res["result"] == "miss":
            return "eau"
        if res["result"] == "hit":
            return f"TOUCHÉ sur {res['ship']}"
        return f"COULÉ : {res['ship']} !"

    def get_state(self, player_shot=None, natacha_shot=None) -> dict:
        with self._lock:
            return {
                "valid": True,
                "turn": self.turn,
                "winner": self.winner,
                "comment": self.last_comment,
                "natacha_notes": self.natacha_notes,
                "history": list(self.history),
                "player_board": self.player_board.to_dict(reveal_ships=True),
                "natacha_board": self.natacha_board.to_dict(reveal_ships=bool(self.winner)),
                "last_player_shot": player_shot,
                "last_natacha_shot": natacha_shot,
            }

