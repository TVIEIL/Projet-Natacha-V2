# Natacha IA Multi-Backend avec XTTS V2 et Natacha Dashboard

![Architecture Natacha V2](assets/architecture_NatachaV2.jpeg)

Natacha est un assistant personnel modulaire, souverain et chiffré de bout en bout, conçu pour fonctionner sur un cluster de machines hétérogènes. Contrairement aux solutions monolithiques, Natacha fragmente l'intelligence (Cerveau, Oreille, Bouche, Dashboard HTTPS et Serveur de Communication/Savoir) pour exploiter le meilleur de chaque architecture matérielle (Intel Core, AMD Ryzen, Rockchip SBC).

### Comment utiliser Natacha ?

Le système dispose d'un micro-casque USB sans fil ainsi que d'une **dictée vocale locale directement intégrée au Dashboard Web (HTTPS)** pour échanger vocalement avec Natacha depuis un PC ou un smartphone. Chaque interaction vocale sur le micro-casque s'amorce par le mot-clé d'appel `"Natacha "`, suivi de votre demande.

1. **Interroger les connaissances générales du modèle** Posez une question dont la réponse est puisée directement dans les données internes du modèle :

   > *"Natacha, pourquoi le ciel est bleu ?"*

2. **Consulter la base de connaissances Kiwix** Demandez à Natacha de chercher de l'information hors ligne (hébergée sur le serveur dédié) :

   > *"Natacha, lis-moi un article Kiwix sur l'intrication quantique."*

   *Note : Au lieu de lire brutalement les résultats bruts de la recherche, Natacha synthétise et résume le contenu pour vous.*

3. **Interroger la base relationnelle (ChromaDB)** Accédez aux informations personnelles ou contextuelles préalablement enregistrées :

   > *"Natacha, qui est Thierry Vieil ?"*

4. **Suivre l'actualité** Natacha interroge périodiquement une dizaine de flux RSS et les stocke dans sa base de données locale :

   > *"Natacha, parle-moi de l'actualité du dimanche 9 août 2026."*

   *Note : Là encore, Natacha évite la simple restitution brute et vous propose un résumé synthétique de l'information disponible.*

### Comment enregistrer une nouvelle information ?

Pour alimenter la base de données relationnelle ChromaDB par la voix, formulez simplement votre phrase d'enregistrement :

> *"Natacha, enregistre que Thierry Vieil est né à Lille."*

Si vous posez ultérieurement la question *"Natacha, où est né Thierry Vieil ?"*, Natacha sera en mesure de retrouver la réponse dans sa base ChromaDB.

### Commandes d'administration vocale

* **Diagnostic du cluster :** *"Natacha, analyse fonctionnement Natacha"*
* **Redémarrage des services :** *"Natacha, redémarrage des services Natacha"*
* **Arrêt complet :** *"Natacha, arrêt complet assistante Natacha"*

 

Démonstration : [![Vidéo de démo](https://img.youtube.com/vi/ivVGWKrNOFM/hqdefault.jpg)](https://www.youtube.com/watch?v=ivVGWKrNOFM)

---

## 🏗️ Architecture du Système

Le projet repose sur une communication distribuée, hybride et sécurisée :

* **MQTT / WSS (Broker centralisé `Mosquitto`) :** Pour la logique de contrôle, le routage des messages, la supervision des services `systemd` et les échanges texte/audio web chiffrés via WebSocket sécurisé (`wss://192.168.1.80:9001`).
* **UDP / GStreamer :** Pour le transport audio basse latence entre les nœuds.

![Gstream sur oreille-natacha](assets/bouche_receveur_final_v_1_0.png)

### Les Piliers du Cluster

* **L'Oreille (Transcription) :** Capture audio et conversion STT (Speech-To-Text) via `medium-Whisper`. ![Oreille Natacha](assets/oreille_natacha_v_1_30.png)
* **Le Cerveau (Inférence) :** LLM local (`llama.cpp`) accéléré par **Vulkan** (et/ou CPU selon le nœud) pour le raisonnement, la gestion des commandes et la mémoire vectorielle `ChromaDB`.
* **La Bouche (Synthèse Vocale) :** `XTTS v2` sous PyTorch/CUDA pour une synthèse vocale ultra-réaliste avec clonage de voix, sortie audio physique et diffusion vers le Dashboard.
* **Natacha - Dashboard (HTTPS) :** Interface web sécurisée (`https://192.168.1.80:8090`) de supervision et de contrôle en temps réel des nœuds (`start` / `stop` / `restart` des services `systemd`), de suivi des flux MQTT et d'interaction vocale locale via navigateur (PC & mobile). ![Nouveau Natacha Dashboard](assets/dashboard-natacha.png)
* **Serveur de Communication, Savoir & Maintenance (`mqtt-kiwix`) :** Nœud hébergeant le broker MQTT/WSS (`Mosquitto`), le serveur de connaissances hors-ligne (`Kiwix`), le cache de paquets (`apt-cacher-ng`) et l'orchestration `Ansible`.

 

## 🚀 Compatibilité Matérielle (Multi-Backend)

Le projet exploite les accélérateurs matériels disponibles sur chaque machine, y compris **Vulkan** pour l'inférence LLM multi-vendeur (`llama.cpp`) sans dépendre exclusivement d'un SDK propriétaire :

| Hardware | Backend Accelerators | Utilisation Optimale |
| :--- | :--- | :--- |
| **Intel ULTRA** | Core Ultra 9 185H (Arc iGPU via **Vulkan**) / 32 Go RAM DDR5 (2x 16 Go 5600 MHz) | Cerveau (Inférence LLM `llama.cpp` avec déchargement Vulkan) |
| **Intel Core** | Intel Core i5 14th gen (AVX-512) / 32 Go RAM | Oreille (`medium-Whisper` STT) |
| **Intel Core** | Intel Core i9 / GPU NVIDIA CUDA | Bouche (`XTTS v2` - Synthèse Vocale) |
| **AMD Ryzen** | AMD Ryzen 7 5800U/ 16 Go RAM | Hub `mqtt-kiwix` (Mosquitto WSS, Kiwix ZIM, Dashboard HTTPS & Ansible) |

 

# 🛠️ Installation & Déploiement

## 📋 Prérequis Système

Le projet Natacha est développé et optimisé pour **Ubuntu 24.04 / 26.04 LTS**. L'utilisation de ces versions garantit la stabilité des flux audio, le support de la reconnaissance vocale locale dans les navigateurs modernes et la gestion propre des environnements Conda. Pour le backend **Vulkan** du Cerveau, assurez-vous d'avoir les pilotes GPU à jour ainsi que `vulkan-tools` / `glslc` (`vulkaninfo` fonctionnel).

## 🚀 Installation Rapide (Recommandé)

Si votre système est prêt, vous pouvez installer automatiquement le module de votre choix (L'oreille, Le cerveau, La bouche ou Le Hub) grâce au script d'installation unifié. Ce script crée l'environnement Conda, installe les dépendances avec `pip` et configure le service `systemd`.

```bash
# 1. Cloner le dépôt dans le dossier Natacha-Project
git clone https://github.com/TVIEIL/Projet-Natacha-V2.git Natacha-Project

# 2. Accéder au dossier
cd ~/Natacha-Project

# 3. Rendre le script exécutable et lancer l'installation
chmod +x install.sh
./install.sh
```

![script install.sh](assets/install_sh.png)

---

### 1. Installation manuelle de Miniconda3 (Commun à tous les nœuds)

Si Miniconda n'est pas encore présent sur votre système (PC Intel/AMD) :

```bash
wget https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh
./Miniconda3-latest-Linux-x86_64.sh
```

Validez l'installation, autorisez `conda init` et acceptez les conditions d'utilisation si nécessaire :

```bash
conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main
conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r
source ~/.bashrc
```

---

## 👂 L'Oreille (Nœud STT & Audio)

1. **Création et activation de l'environnement :**

```bash
conda create -n oreille_natacha python=3.11 -y
conda activate oreille_natacha
```

2. **Clonage et installation des dépendances :**

```bash
git clone https://github.com/TVIEIL/Projet-Natacha-V2.git Natacha-Project
cd ~/Natacha-Project/modules/ear

conda install -c conda-forge pyaudio -y
pip install -r requirements.txt
```

3. **Calibrage Audio et Configuration :** Branchez votre micro-casque et lancez :

```bash
python3 setup_audio.py
```

![Setup Audio](assets/setup_audio.png)

Copiez et remplissez vos identifiants dans `secrets_natacha.py`.

4. **Service Systemd (Mode Utilisateur) :**

```bash
mkdir -p ~/.config/systemd/user/
cat << EOF > ~/.config/systemd/user/oreille_natacha.service
[Unit]
Description=Oreille de Natacha (Whisper) - User Mode
After=default.target

[Service]
Type=simple
WorkingDirectory=%h/Natacha-Project/modules/ear
Environment=PYTHONUNBUFFERED=1
ExecStartPre=/bin/sleep 10
ExecStart=%h/miniconda3/envs/oreille_natacha/bin/python3 %h/Natacha-Project/modules/ear/oreille_v1_30.py
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now oreille_natacha.service
```

---

## 🧠 Le Cerveau (Nœud Cognitif & LLM)

Le Cerveau utilise `llama.cpp` compilé avec le backend **Vulkan** (`-DGGML_VULKAN=ON`) afin de décharger une partie ou la totalité des couches du modèle sur le GPU/iGPU tout en conservant la compatibilité CPU.

1. **Compilation de `llama.cpp` (avec support Vulkan) :**

```bash
cd ~
git clone https://github.com/ggerganov/llama.cpp
cd llama.cpp
mkdir -p build && cd build
cmake .. -DGGML_VULKAN=ON
cmake --build . --config Release -j
```

*(Vérifiez la détection du périphérique Vulkan avec `vulkaninfo --summary` ou `./bin/llama-server --list-devices`.)*

2. **Téléchargement du Modèle :**

```bash
mkdir -p ~/modeles_natacha
cd ~/modeles_natacha
wget https://huggingface.co/bartowski/Mistral-Nemo-Instruct-2407-GGUF/resolve/main/Mistral-Nemo-Instruct-2407-Q4_K_M.gguf
```

3. **Environnement Python du Cerveau :**

```bash
conda create -n cerveau_natacha python=3.11 -y
conda activate cerveau_natacha
pip install -r ~/Natacha-Project/modules/brain/requirements.txt
```

4. **Service Systemd du Cerveau :**

```bash
cat << EOF > ~/.config/systemd/user/natacha-brain.service
[Unit]
Description=Cerveau de Natacha - Serveur Llama.cpp (Vulkan)
After=network.target

[Service]
LimitMEMLOCK=infinity
WorkingDirectory=%h/llama.cpp
ExecStart=%h/llama.cpp/build/bin/llama-server \
    -m %h/modeles_natacha/Mistral-Nemo-Instruct-2407-Q4_K_M.gguf \
    --n-gpu-layers 99 \
    --ctx-size 8192 \
    --parallel 1 \
    --threads 6 \
    --threads-batch 16 \
    --flash-attn on \
    --cache-type-k q8_0 \
    --cache-type-v q8_0 \
    --cache-reuse 256 \
    --mlock \
    --host 127.0.0.1 \
    --port 8000
Restart=always
RestartSec=10
MemoryMax=24.0G
MemoryHigh=20.0G

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now natacha-brain.service
```

*(Ajustez `--n-gpu-layers` selon la VRAM/mémoire partagée disponible : `0` pour du 100 % CPU, ou une valeur intermédiaire en cas de saturation Vulkan.)*

---

## 👄 La Bouche (Nœud Synthèse Vocale - XTTS v2)

La Bouche utilise `XTTS v2` propulsé par PyTorch avec accélération CUDA.

1. **Environnement Conda dédié (`bouche_natacha`) :**

```bash
conda create -n bouche_natacha python=3.10 -y
conda activate bouche_natacha
```

2. **Installation de PyTorch (CUDA 12.1) :**

```bash
pip install "torch==2.5.1+cu121" "torchaudio==2.5.1+cu121" "torchvision==0.20.1+cu121" --index-url https://download.pytorch.org/whl/cu121
```

3. **Dépendances et versions figées (`requirements.txt`) :**

```bash
cd ~/Natacha-Project/modules/mouth
pip install -r requirements.txt
```

*(Le `requirements.txt` inclut `transformers==4.40.0`, `TTS==0.22.0`, `numpy==1.22.0`, `networkx==2.8.8` et `setuptools==70.0.0`.)*

4. **Service Systemd de la Bouche (`natachamouth.service`) :**

```bash
mkdir -p ~/.config/systemd/user/
cat << EOF > ~/.config/systemd/user/natachamouth.service
[Unit]
Description=Bouche de Natacha - Synthèse Vocale (XTTS v2 / GStreamer)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/Natacha-Project/modules/mouth
ExecStart=%h/miniconda3/envs/bouche_natacha/bin/python3 main.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now natachamouth.service
```

---

## 📊 Natacha - Dashboard HTTPS, Sécurité WSS & Supervision Ansible (`mqtt-kiwix`)

Le module `modules/mqtt-kiwix/` centralise l'interface de contrôle HTTPS, le chiffrement TLS du broker MQTT et la supervision des nœuds via Ansible.

1. **Fonctionnalités clés :**

   * **Serveur Web HTTPS (`https_server.py`) :** Sert l'interface du Dashboard sur le port `8090` (`https://192.168.1.80:8090`) à l'aide d'un certificat TLS local (`~/mqtt/data/certs/natacha.crt` et `natacha.key`), créant un contexte sécurisé requis par les navigateurs modernes.
   * **Broker MQTT over WSS :** Communication temps réel chiffrée entre le navigateur et Mosquitto sur le port `9001` (`wss://192.168.1.80:9001`).
   * **Dictée vocale locale & retour audio :** Reconnaissance vocale intégrée directement dans le navigateur (compatible traitement 100 % hors-ligne sous Firefox) avec bouton **🎙️ DICTER** et lecture automatique des réponses audio synthétisées (`natacha/dashboard/audio`).
   * **Supervision & contrôle distant (`ansible-nodes/`) :** Déploiement automatisé via `deploy_agent.yml` d'un agent léger (`agent_services.py` / `natacha-agent.service`) sur chaque machine du cluster pour afficher l'état des services en temps réel et les piloter (`Start`, `Stop`, `Restart`) d'un clic depuis l'interface web.

2. **Lancement du Dashboard et déploiement des agents :**

```bash
# Démarrer le service du Dashboard HTTPS
systemctl --user daemon-reload
systemctl --user enable --now natacha-dashboard.service

# Déployer l'agent de supervision MQTT sur tous les nœuds du cluster
cd ~/Natacha-Project/modules/mqtt-kiwix/ansible-nodes
ansible-playbook -i hosts deploy_agent.yml --ask-become-pass
```

---

## 📡 Topologie des Flux MQTT & Réseau

* `natacha/question` 📥 Réception du texte de l'Oreille (ou du Dashboard vocal) vers le Cerveau.
* `natacha/reponse` 📤 Envoi de la réponse (phrase par phrase) vers la Bouche et le Dashboard.
* `natacha/dashboard/audio` 🔊 Diffusion des fichiers audio WAV synthétisés vers l'interface web.
* `natacha/apprendre` 💾 Mémorisation d'une nouvelle connaissance dans `ChromaDB`.
* `natacha/cluster/status/#` & `natacha/cluster/cmd/#` 🖥️ Télémétrie et commandes `systemd` des nœuds du cluster.
* **Broker MQTT/WSS (`9001`), Dashboard HTTPS (`8090`), `apt-cacher-ng` (`3142`) & Kiwix :** Hébergés sur le serveur dédié (`192.168.1.80`).

---

## 📚 Base de Connaissances (Kiwix)

Pour alimenter la base de connaissances locale (RAG) sur le serveur dédié :

* **Fichier préconisé :** `wikipedia_fr_physics_maxi_2026-04.zim` (ou version plus récente).
* **Téléchargement :** https://download.kiwix.org/zim/wikipedia/

---

## 📦 Remerciements & Dépendances Clés

* **coqui-ai/TTS (XTTS v2)** - Synthèse vocale neuronale avancée avec clonage de voix.
* **ggerganov/llama.cpp** - Inférence LLM locale ultra-rapide (backends CPU & Vulkan).
* **Vulkan (Khronos Group)** - Accélération GPU portable pour l'inférence `llama.cpp`.
* **openai/whisper / Faster-Whisper** - Transcription STT.
* **Eclipse Paho MQTT & Mosquitto** - Messagerie asynchrone sécurisée (TLS/WSS) du cluster.
* **chroma-core/chroma** - Mémoire vectorielle à long terme.
* **Ansible** - Orchestration, mise à jour (`apt-cacher-ng`) et supervision des nœuds.
* **Google Gemini** - Co-développeur IA pour l'architecture, le débogage et la documentation.

Développé par **Thierry VIEIL** - 2026
