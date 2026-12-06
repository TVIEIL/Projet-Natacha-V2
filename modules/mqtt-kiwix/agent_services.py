#!/usr/bin/env python3
import json
import os
import re
import shutil
import socket
import subprocess
import threading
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

context_saved_event = threading.Event()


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


def executer_ansible(client):
    client.publish("natacha/cluster/ansible/status", json.dumps({
        "state": "running",
        "msg": "🔄 Exécution de update.yml sur le cluster en cours..."
    }))
    ansible_dir = os.path.expanduser("~/ansible-nodes")
    try:
        ansible_bin = shutil.which("ansible-playbook") or "/usr/bin/ansible-playbook"
        cmd = [ansible_bin, "-i", "hosts", "update.yml"]

        env = os.environ.copy()
        env["ANSIBLE_HOST_KEY_CHECKING"] = "False"

        proc = subprocess.Popen(
            cmd,
            cwd=ansible_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True
        )
        for line in proc.stdout:
            clean = line.strip()
            if clean.startswith(("TASK [", "ok:", "changed:", "failed:", "unreachable:")) or "ok=" in clean:
                client.publish("natacha/cluster/ansible/log", clean)
        proc.wait()

        if proc.returncode == 0:
            client.publish("natacha/cluster/ansible/status", json.dumps({
                "state": "done",
                "msg": "✅ Mise à jour Ansible (update.yml) terminée avec succès."
            }))
        else:
            client.publish("natacha/cluster/ansible/status", json.dumps({
                "state": "error",
                "msg": f"❌ Ansible terminé avec code {proc.returncode}."
            }))
    except Exception as e:
        client.publish("natacha/cluster/ansible/status", json.dumps({
            "state": "error",
            "msg": f"❌ Erreur Ansible : {e}"
        }))


def sequence_extinction_cluster(client, save_ctx=True):
    if save_ctx:
        context_saved_event.clear()
        client.publish("natacha/cluster/shutdown/log", "💾 Sauvegarde du contexte sur cerveau-natacha...")
        client.publish("natacha/system/save_context", "save")
        if context_saved_event.wait(timeout=6.0):
            client.publish("natacha/cluster/shutdown/log", "✅ Contexte sauvegardé avec succès.")
        else:
            client.publish("natacha/cluster/shutdown/log", "⚠️ Délai dépassé pour la sauvegarde (poursuite de l'arrêt).")
        time.sleep(1)

    client.publish("natacha/cluster/shutdown/log", "⏻ Extinction des nœuds satellites (oreille, cerveau, bouche)...")
    client.publish("natacha/system/shutdown_node", "all")
    time.sleep(3)
    client.publish("natacha/cluster/shutdown/log", "⏻ Extinction de mqtt-kiwix dans 2 secondes...")
    time.sleep(2)
    subprocess.Popen(["sudo", "-n", "/sbin/shutdown", "-h", "now"])


def on_connect(client, userdata, flags, rc, properties=None):
    client.subscribe(TOPIC_CMD)
    client.subscribe("natacha/system/shutdown_node")
    if NOEUD == "mqtt-kiwix":
        client.subscribe("natacha/cluster/ansible")
        client.subscribe("natacha/cluster/shutdown")
        client.subscribe("natacha/system/context_saved")
    publier_etat(client)


def on_message(client, userdata, msg):
    try:
        topic = msg.topic

        if topic == "natacha/system/context_saved" and NOEUD == "mqtt-kiwix":
            context_saved_event.set()
            return

        if topic == "natacha/cluster/ansible" and NOEUD == "mqtt-kiwix":
            threading.Thread(target=executer_ansible, args=(client,), daemon=True).start()
            return

        if topic == "natacha/cluster/shutdown" and NOEUD == "mqtt-kiwix":
            try:
                payload = json.loads(msg.payload.decode())
                save_ctx = payload.get("save_context", True)
            except Exception:
                save_ctx = True
            threading.Thread(target=sequence_extinction_cluster, args=(client, save_ctx), daemon=True).start()
            return

        if topic == "natacha/system/shutdown_node" and NOEUD != "mqtt-kiwix":
            subprocess.Popen(["sudo", "-n", "/sbin/shutdown", "-h", "now"])
            return

        if topic == TOPIC_CMD:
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
client.will_set(
    TOPIC_STATUS,
    json.dumps({"noeud": NOEUD, "online": False, "ip_wifi": None, "internet_ok": False, "services": {}}),
    retain=True
)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

while True:
    publier_etat(client)
    time.sleep(5)
