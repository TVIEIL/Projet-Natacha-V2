#!/usr/bin/env python3
import json
import socket
import subprocess
import time
import paho.mqtt.client as mqtt

BROKER = "192.168.1.80"
PORT = 1883
NOEUD = socket.gethostname()

# Format: (nom_service, is_user_service)
SERVICES_PAR_NOEUD = {
    "cerveau-natacha": [
        ("cerveau_natacha.service", True),
        ("natacha-brain.service", True),
    ],
    "oreille-natacha": [
        ("oreille_natacha.service", True),
        ("natacha-brain.service", True),
    ],
    "bouche-natacha": [
        ("natachamouth.service", False),
    ],
    "mqtt-kiwix": [
        ("apt-cacher-ng.service", False),
        ("natacha-dashboard.service", False),
    ],
}

SERVICES_AUTORISES = dict(SERVICES_PAR_NOEUD.get(NOEUD, []))
TOPIC_STATUS = f"natacha/systeme/{NOEUD}/status"
TOPIC_CMD = f"natacha/systeme/{NOEUD}/cmd"


def etat_service(service, is_user):
    cmd = ["systemctl", "--user", "is-active", service] if is_user else ["systemctl", "is-active", service]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.stdout.strip() or "unknown"


def publier_etat(client):
    etats = {srv: etat_service(srv, is_usr) for srv, is_usr in SERVICES_AUTORISES.items()}
    payload = json.dumps({
        "noeud": NOEUD,
        "online": True,
        "services": etats,
        "ts": int(time.time())
    })
    client.publish(TOPIC_STATUS, payload, retain=True)


def on_connect(client, userdata, flags, rc, properties=None):
    client.subscribe(TOPIC_CMD)
    publier_etat(client)


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode())
        service = data.get("service")
        action = data.get("action")

        if service not in SERVICES_AUTORISES or action not in {"start", "stop", "restart"}:
            return

        is_user = SERVICES_AUTORISES[service]
        cmd = ["systemctl", "--user", action, service] if is_user else ["sudo", "systemctl", action, service]
        subprocess.run(cmd, check=False)
        time.sleep(1)
        publier_etat(client)
    except Exception as e:
        print(f"Erreur commande: {e}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.will_set(TOPIC_STATUS, json.dumps({"noeud": NOEUD, "online": False, "services": {}}), retain=True)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

while True:
    publier_etat(client)
    time.sleep(5)
