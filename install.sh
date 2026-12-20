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

set -e  # Arrête le script en cas d'erreur

# Couleurs
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

# 1. On définit d'abord où on est
CURRENT_DIR_NAME=$(basename "$PWD")

# 2. Vérification de sécurité sur le nom du dossier
if [[ "$CURRENT_DIR_NAME" != "Natacha-Project" ]]; then
    echo -e "${YELLOW}Le dossier actuel ($CURRENT_DIR_NAME) ne s'appelle pas 'Natacha-Project'.${NC}"
    echo -e "Renommage automatique..."
    cd ..
    mv -- "$CURRENT_DIR_NAME" "Natacha-Project"
    cd "Natacha-Project"
    echo -e "${GREEN}Dossier renommé avec succès.${NC}"
fi

# 3. Définition de PROJECT_ROOT et de l'utilisateur courant
PROJECT_ROOT=$(pwd)
CURRENT_USER=$USER

echo -e "${GREEN}-------------------------------------------------------"
echo "   Installation du Projet Natacha - Cluster IA"
echo -e "-------------------------------------------------------${NC}"

# Vérification des droits sudo avant de commencer
echo "Vérification des droits d'administration..."
if sudo -v &> /dev/null; then
    echo "Droits sudo validés."
else
    echo -e "${RED}Erreur : Vous devez avoir les droits sudo pour lancer l'installation.${NC}"
    exit 1
fi

echo "Quel module installer sur cette machine ?"
echo "1) L'Oreille"
echo "2) Le Cerveau"
echo "3) La Bouche"
echo "4) Le Hub (MQTT / Kiwix / Dashboard)"
echo "5) Quitter"
read -p "Votre choix [1-5] : " choice

# Gestion de l'option Quitter
if [[ "$choice" == "5" || -z "$choice" ]]; then
    echo "Annulation."
    exit 0
fi

# Ajout crucial de l'utilisateur au groupe audio pour les accès matériels
echo -e "${YELLOW}Ajout de l'utilisateur $CURRENT_USER au groupe 'audio'...${NC}"
sudo usermod -aG audio "$CURRENT_USER"

# Paquets système communs à tous les nœuds (réseau, montage NFS NAS, outils de sauvegarde)
echo -e "${YELLOW}Installation des outils système communs (iw, iproute2, nfs-common, zstd, rsync, sqlite3)...${NC}"
sudo apt update && sudo apt install -y iw iproute2 nfs-common zstd rsync sqlite3

# --- Configuration du montage NFS résilient vers nas-natacha (192.168.1.130) ---
NAS_IP="192.168.1.130"
NAS_EXPORT="/srv/nas"
NAS_MOUNT="/mnt/nas"

if ! hostname -I | grep -qw "$NAS_IP"; then
    echo -e "${YELLOW}Configuration du montage NFS vers nas-natacha ($NAS_IP)...${NC}"
    sudo mkdir -p "$NAS_MOUNT"
    FSTAB_ENTRY="${NAS_IP}:${NAS_EXPORT} ${NAS_MOUNT} nfs defaults,_netdev,nofail,soft,timeo=30,retrans=2 0 0"
    if ! grep -qF "${NAS_IP}:${NAS_EXPORT}" /etc/fstab; then
        echo "$FSTAB_ENTRY" | sudo tee -a /etc/fstab > /dev/null
        echo -e "${GREEN}Entrée ajoutée dans /etc/fstab.${NC}"
    fi
    sudo mount -a 2>/dev/null || echo -e "${YELLOW}NAS hors ligne ou injoignable pour le moment (montage ignoré sans erreur).${NC}"
fi

# --- Fonction pour installer un service systemd utilisateur ---
deploy_service() {
    local MODULE_PATH=$1    # ex: ear
    local SERVICE_NAME=$2    # ex: oreille_natacha

    echo -e "${GREEN}Installation du service utilisateur $SERVICE_NAME...${NC}"
    mkdir -p ~/.config/systemd/user/
    local TARGET_SERVICE="$HOME/.config/systemd/user/$SERVICE_NAME.service"

    cp "$PROJECT_ROOT/scripts_systemd/$MODULE_PATH/$SERVICE_NAME.service" "$TARGET_SERVICE"

    # 1. Remplacement de 'vieil' par l'utilisateur actuel
    sed -i "s/vieil/$CURRENT_USER/g" "$TARGET_SERVICE"

    # 2. Remplacement de %h par le chemin absolu du dossier personnel
    sed -i "s|%h|$HOME|g" "$TARGET_SERVICE"

    # 3. Injection sécurisée des variables d'environnement PipeWire sous [Service]
    local RUN_DIR="/run/user/$(id -u)"
    sed -i "/^\[Service\]/a Environment=\"DBUS_SESSION_BUS_ADDRESS=unix:path=$RUN_DIR/bus\"" "$TARGET_SERVICE"
    sed -i "/^\[Service\]/a Environment=\"PULSE_SERVER=unix:$RUN_DIR/pulse/native\"" "$TARGET_SERVICE"
    sed -i "/^\[Service\]/a Environment=\"XDG_RUNTIME_DIR=$RUN_DIR\"" "$TARGET_SERVICE"

    # Activation
    systemctl --user daemon-reload
    systemctl --user enable "$SERVICE_NAME.service"
    echo -e "${GREEN}Service $SERVICE_NAME configuré et activé pour l'utilisateur $CURRENT_USER !${NC}"
}

# --- Fonction pour installer les timers de sauvegarde NAS ---
deploy_backup_timers() {
    local INCLUDE_CHROMA=$1  # "yes" pour le Cerveau, "no" pour les autres nœuds
    mkdir -p "$HOME/.config/systemd/user"
    chmod +x "$PROJECT_ROOT/scripts/"*.sh 2>/dev/null || true

    # Sauvegarde code & configuration (tous les nœuds)
    cat <<EOF > "$HOME/.config/systemd/user/natacha-backup-config.service"
[Unit]
Description=Sauvegarde résiliente du code et des configs vers nas-natacha

[Service]
Type=oneshot
Nice=19
IOSchedulingClass=idle
ExecStart=$PROJECT_ROOT/scripts/backup_config_nas.sh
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

    # Sauvegarde ChromaDB (Cerveau uniquement)
    if [[ "$INCLUDE_CHROMA" == "yes" ]]; then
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
    local MODULE_PATH=$1    # ex: mqtt-kiwix
    local SERVICE_NAME=$2    # ex: kiwix

    echo -e "${GREEN}Installation du service système $SERVICE_NAME...${NC}"
    local TMP_SERVICE="/tmp/$SERVICE_NAME.service"
    cp "$PROJECT_ROOT/scripts_systemd/$MODULE_PATH/$SERVICE_NAME.service" "$TMP_SERVICE"

    sed -i "s/vieil/$CURRENT_USER/g" "$TMP_SERVICE"
    sed -i "s|/home/vieil|$HOME|g" "$TMP_SERVICE"

    sudo mv "$TMP_SERVICE" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo systemctl daemon-reload
    sudo systemctl enable --now "$SERVICE_NAME.service"
    echo -e "${GREEN}Service système $SERVICE_NAME configuré et démarré !${NC}"
}

# --- Fonction utilitaire pour créer un environnement Conda s'il n'existe pas ---
ensure_conda_env() {
    local ENV_NAME=$1
    if ! "$HOME/miniconda3/bin/conda" env list | grep -qE "^${ENV_NAME}\s"; then
        "$HOME/miniconda3/bin/conda" create -n "$ENV_NAME" python=3.10 -y
    else
        echo -e "${YELLOW}L'environnement Conda '$ENV_NAME' existe déjà, mise à jour des paquets...${NC}"
    fi
}

# --- Fonction : téléchargement et compilation de llama.cpp avec Vulkan ---
setup_llama_cpp_vulkan() {
    local LLAMA_DIR="$HOME/llama.cpp"
    local MODEL_DIR="$HOME/modeles_natacha"
    local MODEL_FILE="$MODEL_DIR/Mistral-Nemo-Instruct-2407-Q4_K_M.gguf"
    local MODEL_URL="https://huggingface.co/bartowski/Mistral-Nemo-Instruct-2407-GGUF/resolve/main/Mistral-Nemo-Instruct-2407-Q4_K_M.gguf"

    echo -e "${YELLOW}Installation des dépendances Vulkan (libvulkan-dev, vulkan-tools, glslc)...${NC}"
    sudo apt install -y git libvulkan-dev vulkan-tools glslc || sudo apt install -y git libvulkan-dev vulkan-tools

    echo -e "${YELLOW}Vérification des périphériques Vulkan disponibles...${NC}"
    vulkaninfo --summary 2>/dev/null | head -n 30 || echo -e "${YELLOW}Avertissement : vulkaninfo non concluant (vérifiez les pilotes GPU/iGPU).${NC}"

    if [ ! -d "$LLAMA_DIR/.git" ]; then
        echo -e "${YELLOW}Clonage de llama.cpp dans $LLAMA_DIR...${NC}"
        git clone --depth 1 https://github.com/ggerganov/llama.cpp "$LLAMA_DIR"
    else
        echo -e "${YELLOW}Mise à jour de llama.cpp dans $LLAMA_DIR...${NC}"
        git -C "$LLAMA_DIR" pull --ff-only || true
    fi

    echo -e "${YELLOW}Compilation de llama.cpp avec backend Vulkan (-DGGML_VULKAN=ON)...${NC}"
    cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release
    cmake --build "$LLAMA_DIR/build" --config Release -j"$(nproc)"

    if [ -x "$LLAMA_DIR/build/bin/llama-server" ]; then
        echo -e "${GREEN}llama-server compilé avec succès.${NC}"
        "$LLAMA_DIR/build/bin/llama-server" --list-devices 2>/dev/null || true
    fi

    echo -e "${YELLOW}Téléchargement du modèle GGUF dans $MODEL_DIR...${NC}"
    mkdir -p "$MODEL_DIR"
    if command -v wget &> /dev/null; then
        wget -c -O "$MODEL_FILE" "$MODEL_URL"
    else
        curl -L -C - -o "$MODEL_FILE" "$MODEL_URL"
    fi
}

# --- 1. Miniconda ---
if ! command -v conda &> /dev/null && [ ! -f "$HOME/miniconda3/bin/conda" ]; then
    echo "Installation de Miniconda..."
    wget https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -O miniconda.sh
    bash miniconda.sh -b -p "$HOME/miniconda3"
    rm -f miniconda.sh
    "$HOME/miniconda3/bin/conda" init bash
fi

export PATH="$HOME/miniconda3/bin:$PATH"

# Acceptation automatique des ToS Conda
echo "Vérification des conditions d'utilisation de Conda..."
"$HOME/miniconda3/bin/conda" tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main || true
"$HOME/miniconda3/bin/conda" tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r || true

# --- 2. Installation par module ---
export XDG_RUNTIME_DIR="/run/user/$(id -u)"

case $choice in
    1)
        echo -e "${GREEN}>>> Configuration OREILLE...${NC}"
        sudo apt update && sudo apt install -y ffmpeg gstreamer1.0-tools portaudio19-dev
        ensure_conda_env "oreille_natacha"
        "$HOME/miniconda3/envs/oreille_natacha/bin/pip" install -r "$PROJECT_ROOT/modules/ear/requirements.txt"

        deploy_service "ear" "oreille_natacha"
        deploy_service "ear" "gstream_natacha"
        deploy_backup_timers "no"
        ;;

    2)
        echo -e "${GREEN}>>> Configuration CERVEAU (Vulkan)...${NC}"
        sudo apt update && sudo apt install -y build-essential cmake
        setup_llama_cpp_vulkan

        ensure_conda_env "cerveau_natacha"
        "$HOME/miniconda3/envs/cerveau_natacha/bin/pip" install -r "$PROJECT_ROOT/modules/brain/requirements.txt"

        deploy_service "brain" "cerveau_natacha"
        deploy_service "brain" "natacha-brain"
        deploy_backup_timers "yes"
        echo -e "${GREEN}Cerveau prêt : llama.cpp (Vulkan) et modèle Mistral-Nemo installés.${NC}"
        ;;

    3)
        echo -e "${GREEN}>>> Configuration BOUCHE...${NC}"
        sudo apt update && sudo apt install -y gstreamer1.0-tools alsa-utils
        ensure_conda_env "bouche_natacha"
        "$HOME/miniconda3/envs/bouche_natacha/bin/pip" install -r "$PROJECT_ROOT/modules/mouth/requirements.txt"

        deploy_service "mouth" "bouche_natacha"
        deploy_backup_timers "no"
        ;;
    4)
        echo -e "${GREEN}>>> Configuration HUB (MQTT / Kiwix / Dashboard)...${NC}"

        # 0. Paquets système Hub (CLI MQTT, TLS, Flask)
        sudo apt update && sudo apt install -y mosquitto-clients openssl python3-flask

        # 1. Vérification et installation de Docker pour Mosquitto
        if ! command -v docker &> /dev/null; then
            echo "Installation de Docker..."
            sudo apt update && sudo apt install -y docker.io
            sudo usermod -aG docker "$CURRENT_USER"
            sudo systemctl enable --now docker
        fi

        # 2. Création des répertoires locaux (alignés sur https_server.py et le dashboard)
        mkdir -p "$HOME/mqtt/config" "$HOME/mqtt/data" "$HOME/mqtt/data/certs" \
                 "$HOME/kiwix" "$HOME/natacha-dashboard/modules" "$HOME/natacha_agent"

        # 3. Génération automatique du fichier mosquitto.conf s'il n'existe pas
        if [ ! -f "$HOME/mqtt/config/mosquitto.conf" ]; then
            echo "Création du fichier mosquitto.conf..."
            cat <<EOF > "$HOME/mqtt/config/mosquitto.conf"
persistence true
persistence_location /mosquitto/data/
log_dest stdout
listener 1883
allow_anonymous true
listener 9001
protocol websockets
max_packet_size 10485760
EOF
        fi

        # 4. Lancement du conteneur Mosquitto
        echo "Lancement du broker MQTT (Mosquitto)..."
        docker stop mosquitto &> /dev/null || true
        docker rm mosquitto &> /dev/null || true
        docker run -d \
          --name mosquitto \
          --restart unless-stopped \
          -p 1883:1883 \
          -p 9001:9001 \
          -v "$HOME/mqtt/config/mosquitto.conf:/mosquitto/config/mosquitto.conf" \
          -v "$HOME/mqtt/data:/mosquitto/data" \
          eclipse-mosquitto

        # 5. Copie des fichiers web, chargeur Flask et modules du Dashboard
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/index.html" "$HOME/natacha-dashboard/"
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/paho-mqtt.js" "$HOME/natacha-dashboard/" 2>/dev/null || true
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/favicon.ico" "$HOME/natacha-dashboard/" 2>/dev/null || true
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/https_server.py" "$HOME/natacha-dashboard/" 2>/dev/null || true
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/module_loader.py" "$HOME/natacha-dashboard/" 2>/dev/null || true
        rsync -a --exclude='__pycache__' "$PROJECT_ROOT/modules/mqtt-kiwix/bataille_navale/" \
              "$HOME/natacha-dashboard/modules/bataille_navale/" 2>/dev/null || true
        cp "$PROJECT_ROOT/modules/mqtt-kiwix/agent_services.py" "$HOME/natacha_agent/"
        chmod +x "$HOME/natacha_agent/agent_services.py"

        # Certificats attendus par https_server.py (~/mqtt/data/certs/)
        CERT_FILE="$HOME/mqtt/data/certs/natacha.crt"
        KEY_FILE="$HOME/mqtt/data/certs/natacha.key"
        if [ ! -f "$CERT_FILE" ] || [ ! -f "$KEY_FILE" ]; then
            echo "Génération d'un certificat SSL auto-signé pour le Dashboard HTTPS..."
            openssl req -x509 -newkey rsa:2048 -nodes \
              -keyout "$KEY_FILE" \
              -out "$CERT_FILE" \
              -days 3650 -subj "/CN=natacha-dashboard"
            chmod 600 "$KEY_FILE"
        fi

        # 6. Ouverture des ports UFW (1883, 9001, 8080, 8090)
        echo "Ouverture des ports UFW (1883, 9001, 8080 et 8090)..."
        sudo ufw allow 1883/tcp
        sudo ufw allow 9001/tcp
        sudo ufw allow 8080/tcp
        sudo ufw allow 8090/tcp

        # 7. Installation des services système natifs Kiwix et Dashboard
        deploy_system_service "mqtt-kiwix" "kiwix"
        deploy_system_service "mqtt-kiwix" "natacha-dashboard"
        deploy_backup_timers "no"

        echo -e "${GREEN}Hub configuré : Mosquitto (Docker), Kiwix et Dashboard HTTPS démarrés !${NC}"
        ;;


    *)
        echo -e "${RED}Choix invalide.${NC}"
        exit 1
        ;;
esac

# --- 3. Finalisation ---
sudo loginctl enable-linger "$USER"
echo -e "${GREEN}Installation terminée ! Pensez à vérifier vos fichiers dans /secrets.${NC}"

