from pathlib import Path
from flask import Blueprint, send_from_directory

bp = Blueprint("pfc_ls", __name__)
MODULE_DIR = Path(__file__).resolve().parent

@bp.route("/")
def index():
    return send_from_directory(MODULE_DIR, "index.html")
