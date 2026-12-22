#!/bin/bash
#
# Copyright 2026 Thierry VIEIL
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
#######################################################
##  Projet Natacha INSTALLATION AUTOMATIQUE DU NOEUD
#######################################################

set -euo pipefail
export GIT_TERMINAL_PROMPT=0

# Couleurs
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

# 1. Refuser un lancement direct en root (préserve les unités --user et linger)
if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    echo -e "${RED}Erreur : lancez install.sh avec votre utilisateur normal (pas via 'sudo ./install.sh').${NC}"
    exit 1
fi

# 2. Définition de PROJECT_ROOT et vérification non destructive du dossier
PROJECT_ROOT="$(pwd)"
CURRENT_DIR_NAME="$(basename "$PROJECT_ROOT")"
CURRENT_USER="${USER:-$(id -un)}"

if [[ "$CURRENT_DIR_NAME" != "Natacha-Project" && "$CURRENT_DIR_NAME" != "Projet-Natacha-V2" ]]; then
    echo -e "${YELLOW}Attention : le dossier courant ($CURRENT_DIR_NAME) n'est ni 'Natacha-Project' ni 'Projet-Natacha-V2'.${NC}"
    echo -e "${YELLOW}Aucun renommage automatique effectué pour préserver Git.${NC}"
fi

echo -e "${GREEN}-------------------------------------------------------"
echo "   Installation du Projet Natacha - Cluster IA"
echo -e "-------------------------------------------------------${NC}"

# Vérification des droits sudo avant de commencer
echo "Vérification des droits d'administration..."
if sudo -v &> /dev/null; then
    echo "Droits sudo validés."
else
    echo -e "${RED}Erreur : vous devez avoir les droits sudo pour lancer l'installation.${NC}"
    exit 1
fi

echo "Quel module installer sur cette machine ?"
echo "1) L'Oreille"
echo "2) Le Cerveau"
echo "3) La Bouche"
echo "4) Le Hub (MQTT / Kiwix / Dashboard)"
echo "5) Quitter"
read -r -p "Votre choix [1-5] : " choice

if [[ "$choice" == "5" \vert{}\vert{} -z "$choice" ]]; then
    echo "Annulation."
    exit 0
fi

# Ajout de l'utilisateur au groupe audio pour les accès matériels
echo -e "${YELLOW}Ajout de l'utilisateur $CURRENT_USER au groupe 'audio'...${NC}"
sudo usermod -aG audio "$CURRENT_USER"

# Paquets système communs à tous les nœuds
echo -e "${YELLOW}Installation des outils système communs (iw, iproute2, nfs-common, zstd, rsync, sqlite3)...${NC}"
sudo apt update && sudo apt install -y iw iproute2 nfs-common zstd rsync sqlite3

# --- Configuration du montage NFS résilient vers nas-natacha (192.168.1.130) ---
NAS_IP="192.168.1.130"
NAS_EXPORT="/srv/nas"
NAS_MOUNT="/mnt/nas"

if ! hostname -I | grep -qw "$NAS_IP"; then
    echo -e "${YELLOW}Configuration du montage NFS vers nas-natacha ($NAS_IP)...${NC}"
    sudo mkdir -p "$NAS_MOUNT"
    FSTAB_ENTRY="${NAS_IP}:${NAS_EXPORT}${NAS_MOUNT} nfs defaults,_netdev,nofail,soft,timeo=30,retrans=2 0 0"
    if ! grep -qF "${NAS_IP}:${NAS_EXPORT}" /etc/fstab; then
        echo "$FSTAB_ENTRY" | sudo tee -a /etc/fstab > /dev/null
        echo -e "${GREEN}Entrée ajoutée dans /etc/fstab.${NC}"
    fi
    if ! mountpoint -q "$NAS_MOUNT"; then
        sudo mount "$NAS_MOUNT" 2>/dev/null \vert{}\vert{} echo -e "${YELLOW}NAS hors ligne ou injoignable pour le moment (montage ignoré sans erreur).${NC}"
    fi
fi

# --- Résolution du chemin du script de sauvegarde config ---
resolve_backup_config_script() {
    if [ -x "$PROJECT_ROOT/scripts/backup_config_nas.sh" ]; then
        echo "$PROJECT_ROOT/scripts/backup_config_nas.sh"
    elif [ -x "$HOME/Natacha-Project/scripts/backup_config_nas.sh" ]; then
        echo "$HOME/Natacha-Project/scripts/backup_config_nas.sh"
    else
        echo "$PROJECT_ROOT/scripts/backup_config_nas.sh"
    fi
}

# --- Fonction pour installer un service systemd utilisateur ---
deploy_service() {
    local MODULE_PATH=$1
    local SERVICE_NAME=$2
    local SRC_SERVICE="$PROJECT_ROOT/scripts_systemd/$MODULE_PATH/$SERVICE_NAME.service"

    if [ ! -f "$SRC_SERVICE" ]; then
        echo -e "${YELLOW}Avertissement : unité utilisateur introuvable ($SRC_SERVICE), étape ignorée.${NC}"
        return 0
    fi

    echo -e "${GREEN}Installation du service utilisateur $SERVICE_NAME...${NC}"
    mkdir -p "$HOME/.config/systemd/user/"
    local TARGET_SERVICE="$HOME/.config/systemd/user/$SERVICE_NAME.service"

    cp "$SRC_SERVICE" "$TARGET_SERVICE"

    sed -i "s/vieil/$CURRENT_USER/g" "$TARGET_SERVICE"
    sed -i "s|%h|$HOME\vert{}g" "$TARGET_SERVICE"

    local RUN_DIR="/run/user/$(id -u)"
    sed -i "/^[Service]/a Environment=\"DBUS_SESSION_BUS_ADDRESS=unix:path=$RUN_DIR/bus\"" "$TARGET_SERVICE"
    sed -i "/^[Service]/a Environment=\"PULSE_SERVER=unix:$RUN_DIR/pulse/native\"" "$TARGET_SERVICE"
    sed -i "/^[Service]/a Environment=\"XDG_RUNTIME_DIR=$RUN_DIR\"" "$TARGET_SERVICE"

    systemctl --user daemon-reload
    systemctl --user enable "$SERVICE_NAME.service"
    echo -e "${GREEN}Service$SERVICE_NAME configuré et activé pour l'utilisateur $CURRENT_USER !${NC}"
}

# --- Fonction pour installer l'agent MQTT utilisateur de supervision ---
deploy_agent_service() {
    local dst="$HOME/.config/systemd/user/natacha-agent.service"
    local src="$PROJECT_ROOT/scripts_systemd/common/natacha-agent.service"
    mkdir -p "$HOME/.config/systemd/user" "$HOME/natacha_agent"

    if [ -f "$src" ]; then
        cp "$src" "$dst"
        sed -i "s/vieil/$CURRENT_USER/g; s|%h|$HOME\vert{}g" "$dst"
    else
        cat <<EOF > "$dst"
[Unit]
Description=Agent MQTT de supervision des services Natacha
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 $HOME/natacha_agent/agent_services.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
    fi

    systemctl --user daemon-reload
    systemctl --user enable --now natacha-agent.service
    echo -e "${GREEN}Agent MQTT natacha-agent.service configuré et démarré !${NC}"
}

# --- Fonction pour installer les timers de sauvegarde NAS ---
deploy_backup_timers() {
    local INCLUDE_CHROMA=$1
    local BACKUP_CONFIG_SCRIPT
    BACKUP_CONFIG_SCRIPT="$(resolve_backup_config_script)"

    mkdir -p "$HOME/.config/systemd/user"
    chmod +x "$PROJECT_ROOT/scripts/"*.sh 2>/dev/null || true

    if [ ! -f "$BACKUP_CONFIG_SCRIPT" ]; then
        echo -e "${YELLOW}Attention :$BACKUP_CONFIG_SCRIPT introuvable (le timer sera activé, à vérifier).${NC}"
    fi

    cat <<EOF > "$HOME/.config/systemd/user/natacha-backup-config.service"
[Unit]
Description=Sauvegarde résiliente du code et des configs vers nas-natacha

[Service]
Type=oneshot
Nice=19
IOSchedulingClass=idle
ExecStart=$BACKUP_CONFIG_SCRIPT
EOF

    cat <<EOF > "$HOME/.config/systemd/user/natacha-backup-config.timer"
[Unit]
Description=Planification quotidienne de la sauvegarde code/config

[Timer]
OnCalendar=*-*-* 03:45:00
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOF

    systemctl --user daemon-reload
    systemctl --user enable --now natacha-backup-config.timer

    if [[ "$INCLUDE_CHROMA" == "yes" ]]; then
        if [[ ! -x "$PROJECT_ROOT/scripts/backup_chroma_nas.sh" ]]; then
            echo -e "${YELLOW}Attention :$PROJECT_ROOT/scripts/backup_chroma_nas.sh introuvable ou non exécutable.${NC}"
        fi
        cat <<EOF > "$HOME/.config/systemd/user/natacha-backup-chroma.service"
[Unit]
Description=Sauvegarde résiliente de ChromaDB vers nas-natacha

[Service]
Type=oneshot
Nice=19
IOSchedulingClass=idle
ExecStart=$PROJECT_ROOT/scripts/backup_chroma_nas.sh
EOF

        cat <<EOF > "$HOME/.config/systemd/user/natacha-backup-chroma.timer"
[Unit]
Description=Planification quotidienne de la sauvegarde ChromaDB

[Timer]
OnCalendar=*-*-* 03:30:00
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOF

        systemctl --user daemon-reload
        systemctl --user enable --now natacha-backup-chroma.timer
    fi

    echo -e "${GREEN}Timers de sauvegarde NAS configurés et activés !${NC}"
}

# --- Fonction pour installer un service systemd système (/etc/systemd/system) ---
deploy_system_service() {
    local MODULE_PATH=$1
    local SERVICE_NAME=$2
    local SRC_SERVICE="$PROJECT_ROOT/scripts_systemd/$MODULE_PATH/$SERVICE_NAME.service"

    if [ ! -f "$SRC_SERVICE" ]; then
        echo -e "${YELLOW}Avertissement : unité système introuvable ($SRC_SERVICE), étape ignorée.${NC}"
        return 0
    fi

    echo -e "${GREEN}Installation du service système $SERVICE_NAME...${NC}"
    local TMP_SERVICE="/tmp/$SERVICE_NAME.service"
    cp "$SRC_SERVICE" "$TMP_SERVICE"

    sed -i "s/vieil/$CURRENT_USER/g" "$TMP_SERVICE"
    sed -i "s|/home/vieil|$HOME\vert{}g" "$TMP_SERVICE"

    sudo mv "$TMP_SERVICE" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo systemctl daemon-reload
    sudo systemctl enable --now "$SERVICE_NAME.service"
    echo -e "${GREEN}Service système $SERVICE_NAME configuré et démarré !${NC}"
}

# --- Fonction : drop-in override du Dashboard HTTPS ---
ensure_dashboard_override() {
    local OVERRIDE_DIR="/etc/systemd/system/natacha-dashboard.service.d"
    local SRC_OVERRIDE="$PROJECT_ROOT/scripts_systemd/mqtt-kiwix/natacha-dashboard.service.d/override.conf"

    if [ ! -d "/etc/systemd/system/natacha-dashboard.service.d" ] && [ ! -f "/etc/systemd/system/natacha-dashboard.service" ]; then
        return 0
    fi

    sudo mkdir -p "$OVERRIDE_DIR"
    if [ -f "$SRC_OVERRIDE" ]; then
        sudo cp "$SRC_OVERRIDE" "$OVERRIDE_DIR/override.conf"
    elif [ ! -f "$OVERRIDE_DIR/override.conf" ]; then
        sudo tee "$OVERRIDE_DIR/override.conf" > /dev/null <<'EOF'
[Service]
Environment="NATACHA_PENDU_LLM=1"
Environment="NATACHA_PENDU_MQTT_TIMEOUT=25.0"
EOF
    fi
    sudo systemctl daemon-reload
}

# --- Fonction utilitaire pour créer un environnement Conda s'il n'existe pas ---
ensure_conda_env() {
    local ENV_NAME=$1
    if ! "$HOME/miniconda3/bin/conda" env list | grep -qE "^${ENV_NAME}[[:space:]]"; then
        "$HOME/miniconda3/bin/conda" create -n "$ENV_NAME" python=3.10 -y
    else
        echo -e "${YELLOW}L'environnement Conda '$ENV_NAME' existe déjà ; installation/mise à jour des dépendances...${NC}"
    fi
}

# --- Fonction : téléchargement et compilation de llama.cpp avec Vulkan ---
setup_llama_cpp_vulkan() {
    local LLAMA_DIR="$HOME/llama.cpp"
    local MODEL_DIR="$HOME/modeles_natacha"
    
