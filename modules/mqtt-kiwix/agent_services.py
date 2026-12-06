#!/usr/bin/env python3
import json
import re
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


def get_wifi_et_internet():
    ip_wifi = None
    try:
        res = subprocess.run(["ip", "-4", "-br", "addr"], capture_output=True, text=True, timeout=2)
        for line in res.stdout.splitlines():
            parts = line.split()
            # Interfaces Wi-Fi Linux : wlan0, wlx..., wlp...
            if len(parts) >= 3 and parts[0].startswith("wl"):
                m = re.search(r'(\d+\.\d+\.\d+\.\d+)', parts[2])
                if m:
                    ip_wifi = m.group(1)
                    break
    except Exception:
        pass

    ping_ok = False
    try:
        res_ping = subprocess.run(["ping", "-c", "1", "-W", "1", "1.1.1.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ping_ok = (res_ping.returncode == 0)
    except Exception:
        pass

    return ip_wifi, ping_ok


def publier_etat(client):
    etats = {srv: etat_service(srv, is_usr) for srv, is_usr in SERVICES_AUTORISES.items()}
    ip_wifi, internet_ok = get_wifi_et_internet()
    payload = json.dumps({
        "noeud": NOEUD,
        "online": True,
        "ip_wifi": ip_wifi,
        "internet_ok": internet_ok,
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
client.will_set(TOPIC_STATUS, json.dumps({"noeud": NOEUD, "online": False, "ip_wifi": None, "internet_ok": False, "services": {}}), retain=True)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

while True:
    publier_etat(client)
    time.sleep(5)
