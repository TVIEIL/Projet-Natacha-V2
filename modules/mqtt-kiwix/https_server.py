#!/usr/bin/env python3
import os
from flask import Flask, render_template
from module_loader import load_modules

# template_folder="." et static_folder="." permettent de garder
# index.html, paho-mqtt.js et favicon.ico directement à la racine
app = Flask(
    __name__,
    template_folder=".",
    static_folder=".",
    static_url_path=""
)

# Charge automatiquement tous les modules actifs dans ./modules/
load_modules(app)


@app.route("/")
def index():
    return render_template("index.html")


if __name__ == "__main__":
    cert = os.path.expanduser("~/mqtt/data/certs/natacha.crt")
    key = os.path.expanduser("~/mqtt/data/certs/natacha.key")

    print("Serveur HTTPS Natacha (Flask + Modules) démarré sur https://0.0.0.0:8090")
    app.run(
        host="0.0.0.0",
        port=8090,
        ssl_context=(cert, key),
        threaded=True
    )

