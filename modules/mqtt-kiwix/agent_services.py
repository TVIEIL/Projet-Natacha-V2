#!/usr/bin/env python3
import json
import os
import re
import socket
import subprocess
import time
import paho.mqtt.client as mqtt

BROKER = "192.168.1.80"
PORT = 1883
NOEUD = socket.gethostname()

# Garantit l'accès au bus systemd --user même en service background
os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")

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
TOPIC_ACK = f"natacha/systeme/{NOEUD}/ack"


def etat_service(service, is_user):
    cmd = ["systemctl", "--user", "is-active", service] if is_user else ["systemctl", "is-active", service]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.stdout.strip() or "unknown"


def dbm_vers_pourcent(dbm):
    if dbm >= -50:
        return 100
    if dbm <= -100:
        return 0
    return 2 * (dbm + 100)


def get_wifi_et_internet():
    iface_wifi = None
    ip_wifi = None
    wifi_dbm = None
    wifi_pct = None
    wifi_tx = None

    try:
        res = subprocess.run(["ip", "-4", "-br", "addr"], capture_output=True, text=True, timeout=2)
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0].startswith("wl"):
                m = re.search(r'(\d+\.\d+\.\d+\.\d+)', parts[2])
                if m:
                    iface_wifi = parts[0]
                    ip_wifi = m.group(1)
                    break
    except Exception:
        pass

    if iface_wifi:
        try:
            res_iw = subprocess.run(["iw", "dev", iface_wifi, "link"], capture_output=True, text=True, timeout=2)
            m_sig = re.search(r'signal:\s*(-?\d+)\s*dBm', res_iw.stdout)
            if m_sig:
                wifi_dbm = int(m_sig.group(1))
                wifi_pct = dbm_vers_pourcent(wifi_dbm)
            m_tx = re.search(r'tx bitrate:\s*([0-9.]+\s*[MG]Bit/s)', res_iw.stdout)
            if m_tx:
                wifi_tx = m_tx.group(1)
        except Exception:
            pass

        if wifi_dbm is None:
            try:
                with open("/proc/net/wireless", "r", encoding="utf-8") as f:
                    for line in f:
                        if iface_wifi in line:
                            cols = line.split()
                            if len(cols) >= 4:
                                wifi_dbm = int(float(cols[3]))
                                wifi_pct = dbm_vers_pourcent(wifi_dbm)
                            break
            except Exception:
                pass

    ping_ok = False
    try:
        res_ping = subprocess.run(["ping", "-c", "1", "-W", "1", "1.1.1.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ping_ok = (res_ping.returncode == 0)
    except Exception:
        pass

    return ip_wifi, wifi_dbm, wifi_pct, wifi_tx, ping_ok


def publier_etat(client):
    etats = {srv: etat_service(srv, is_usr) for srv, is_usr in SERVICES_AUTORISES.items()}
    ip_wifi, wifi_dbm, wifi_pct, wifi_tx, internet_ok = get_wifi_et_internet()
    payload = json.dumps({
        "noeud": NOEUD,
        "online": True,
        "ip_wifi": ip_wifi,
        "wifi_dbm": wifi_dbm,
        "wifi_pct": wifi_pct,
        "wifi_tx": wifi_tx,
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
        cmd = ["systemctl", "--user", action, service] if is_user else ["sudo", "-n", "systemctl", action, service]
        res = subprocess.run(cmd, capture_output=True, text=True)

        client.publish(TOPIC_ACK, json.dumps({
            "noeud": NOEUD,
            "service": service,
            "action": action,
            "ok": res.returncode == 0,
            "erreur": res.stderr.strip() if res.returncode != 0 else ""
        }))

        time.sleep(0.8)
        publier_etat(client)
    except Exception as e:
        print(f"Erreur commande: {e}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.will_set(TOPIC_STATUS, json.dumps({
    "noeud": NOEUD, "online": False, "ip_wifi": None,
    "wifi_dbm": None, "wifi_pct": None, "wifi_tx": None,
    "internet_ok": False, "services": {}
}), retain=True)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

while True:
    publier_etat(client)
    time.sleep(5)
