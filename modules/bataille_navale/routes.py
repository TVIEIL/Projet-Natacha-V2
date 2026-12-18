from flask import Blueprint, jsonify, render_template, request
from .engine import BattleshipGame

bp = Blueprint("bataille_navale", __name__, template_folder="templates")

# Instance de partie en mémoire (suffisant pour un dashboard mono-utilisateur)
game = BattleshipGame()


@bp.route("/")
def index():
    return render_template("bataille_navale.html")


@bp.route("/api/state", methods=["GET"])
def api_state():
    return jsonify(game.get_state())


@bp.route("/api/fire", methods=["POST"])
def api_fire():
    data = request.get_json(silent=True) or {}
    coord = data.get("coord", "")
    result = game.play_turn(coord)
    status_code = 200 if result.get("valid") else 400
    return jsonify(result), status_code


@bp.route("/api/reset", methods=["POST"])
def api_reset():
    game.reset()
    return jsonify(game.get_state())

