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
TOPIC_ACK = f"natacha/systeme/{NOEUD}/ack"

context_saved_event = threading.Event()


# --- BEGIN NATACHA DOCKER SERVICES ---
DOCKER_CONTAINERS_PAR_NOEUD = {
    "mqtt-kiwix": {
        "docker:mqtt_kiwix_1": {"name": "mqtt_kiwix_1", "actions": {"start", "restart", "stop"}},
        "docker:mosquitto": {"name": "mosquitto", "actions": {"restart"}},
    }
}
DOCKER_AUTORISES = DOCKER_CONTAINERS_PAR_NOEUD.get(NOEUD, {})


def etat_docker(container_name):
    try:
        res = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Status}}", container_name],
            capture_output=True, text=True, timeout=3
        )
        if res.returncode == 0:
            state = res.stdout.strip()
            return "active" if state == "running" else (state or "inactive")
        return "unknown"
    except Exception:
        return "unknown"


def executer_docker_cmd(client, srv, action):
    cfg = DOCKER_AUTORISES.get(srv)
    if not cfg:
        ok, err = False, "Conteneur non autorisé"
    elif action not in cfg["actions"]:
        ok, err = False, f"Action '{action}' interdite sur {srv}"
    else:
        try:
            res = subprocess.run(
                ["docker", action, cfg["name"]],
                capture_output=True, text=True, timeout=25
            )
            ok = (res.returncode == 0)
            err = "" if ok else (res.stderr.strip() or f"code {res.returncode}")
        except Exception as e:
            ok, err = False, str(e)

    client.publish(TOPIC_ACK, json.dumps({
        "noeud": NOEUD,
        "service": srv,
        "action": action,
        "ok": ok,
        "erreur": err
    }))
    publier_etat(client)
# --- END NATACHA DOCKER SERVICES ---


def etat_service(service, is_user):
    cmd = ["systemctl", "--user", "is-active", service] if is_user else ["systemctl", "is-active", service]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.stdout.strip() or "unknown"


def get_wifi_et_internet():
    wlan_iface = None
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
                    wlan_iface = parts[0]
                    ip_wifi = m.group(1)
                    break
    except Exception:
        pass

    if wlan_iface:
        try:
            res_iw = subprocess.run(["iw", "dev", wlan_iface, "link"], capture_output=True, text=True, timeout=2)
            m_sig = re.search(r'signal:\s*(-?\d+)\s*dBm', res_iw.stdout)
            if m_sig:
                wifi_dbm = int(m_sig.group(1))
            m_tx = re.search(r'tx bitrate:\s*([0-9.]+\s*[MG]Bit/s)', res_iw.stdout)
            if m_tx:
                wifi_tx = m_tx.group(1)
        except Exception:
            pass

        if wifi_dbm is None:
            try:
                with open("/proc/net/wireless", "r") as f:
                    for line in f:
                        if wlan_iface in line:
                            cols = line.split()
                            if len(cols) >= 4:
                                val = float(cols[3].rstrip("."))
                                wifi_dbm = int(val - 256) if val > 0 else int(val)
                                break
            except Exception:
                pass

        if wifi_dbm is not None:
            wifi_pct = max(0, min(100, int(round((wifi_dbm + 90) * 100 / 60))))

    ping_ok = False
    try:
        res_ping = subprocess.run(["ping", "-c", "1", "-W", "1", "1.1.1.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ping_ok = (res_ping.returncode == 0)
    except Exception:
        pass

    return ip_wifi, wifi_dbm, wifi_pct, wifi_tx, ping_ok


def publier_etat(client):
    etats = {srv: etat_service(srv, is_usr) for srv, is_usr in SERVICES_AUTORISES.items()}
    for srv, cfg in DOCKER_AUTORISES.items():
        etats[srv] = etat_docker(cfg["name"])
    ip_wifi, wifi_dbm, wifi_pct, wifi_tx, internet_ok = get_wifi_et_internet()
    reboot_requis = os.path.exists("/var/run/reboot-required")
    payload = json.dumps({
        "noeud": NOEUD,
        "online": True,
        "ip_wifi": ip_wifi,
        "wifi_dbm": wifi_dbm,
        "wifi_pct": wifi_pct,
        "wifi_tx": wifi_tx,
        "internet_ok": internet_ok,
        "reboot_required": reboot_requis,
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


def redemarrer_noeud(client):
    if NOEUD == "cerveau-natacha":
        context_saved_event.clear()
        client.publish("natacha/system/save_context", "save")
        context_saved_event.wait(timeout=4.0)

    client.publish(TOPIC_ACK, json.dumps({
        "noeud": NOEUD,
        "service": "système",
        "action": "reboot",
        "ok": True,
        "erreur": ""
    }))
    time.sleep(0.5)
    subprocess.Popen(["sudo", "-n", "/sbin/shutdown", "-r", "now"])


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
    if NOEUD in ("mqtt-kiwix", "cerveau-natacha"):
        client.subscribe("natacha/system/context_saved")
    if NOEUD == "mqtt-kiwix":
        client.subscribe("natacha/cluster/ansible")
        client.subscribe("natacha/cluster/shutdown")
    publier_etat(client)


def on_message(client, userdata, msg):
    try:
        topic = msg.topic

        if topic == "natacha/system/context_saved" and NOEUD in ("mqtt-kiwix", "cerveau-natacha"):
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
            action = data.get("action")

            if action == "reboot":
                threading.Thread(target=redemarrer_noeud, args=(client,), daemon=True).start()
                return

            service = data.get("service")
            if isinstance(service, str) and service.startswith("docker:"):
                threading.Thread(target=executer_docker_cmd, args=(client, service, action), daemon=True).start()
                return
            if service not in SERVICES_AUTORISES or action not in {"start", "stop", "restart"}:
                return

            is_user = SERVICES_AUTORISES[service]
            cmd = ["systemctl", "--user", action, service] if is_user else ["sudo", "systemctl", action, service]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            client.publish(TOPIC_ACK, json.dumps({
                "noeud": NOEUD,
                "service": service,
                "action": action,
                "ok": res.returncode == 0,
                "erreur": res.stderr.strip()
            }))
            time.sleep(1)
            publier_etat(client)

    except Exception as e:
        print(f"Erreur commande: {e}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.will_set(
    TOPIC_STATUS,
    json.dumps({
        "noeud": NOEUD,
        "online": False,
        "ip_wifi": None,
        "wifi_dbm": None,
        "wifi_pct": None,
        "wifi_tx": None,
        "internet_ok": False,
        "reboot_required": False,
        "services": {}
    }),
    retain=True
)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

while True:
    publier_etat(client)
    time.sleep(5)
