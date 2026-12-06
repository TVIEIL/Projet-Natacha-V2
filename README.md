# Natacha IA Multi-Backend avec XTTS V2 et Natacha Dashboard

![Architecture Natacha V2](assets/architecture_NatachaV2.jpeg)

Natacha est un assistant personnel modulaire, souverain et chiffré de bout en bout, conçu pour fonctionner sur un cluster de machines hétérogènes. Contrairement aux solutions monolithiques, Natacha fragmente l'intelligence (Cerveau, Oreille, Bouche, Dashboard HTTPS et Serveur de Communication/Savoir) pour exploiter le meilleur de chaque architecture matérielle (Intel Core, AMD Ryzen, Rockchip SBC).

### Comment utiliser Natacha ?

Le système dispose d'un micro-casque USB sans fil ainsi que d'une **dictée vocale locale directement intégrée au Dashboard Web (HTTPS)** pour échanger vocalement avec Natacha depuis un PC ou un smartphone. Chaque interaction vocale sur le micro-casque s'amorce par le mot-clé d'appel `"Natacha "`, suivi de votre demande.

1. **Interroger les connaissances générales du modèle**
   Posez une question dont la réponse est puisée directement dans les données internes du modèle :
   > *"Natacha, pourquoi le ciel est bleu ?"*

2. **Consulter la base de connaissances Kiwix**
   Demandez à Natacha de chercher de l'information hors ligne (hébergée sur le serveur dédié) :
   > *"Natacha, lis-moi un article Kiwix sur l'intrication quantique."*

   *Note : Au lieu de lire brutalement les résultats bruts de la recherche, Natacha synthétise et résume le contenu pour vous.*

3. **Interroger la base relationnelle (ChromaDB)**
   Accédez aux informations personnelles ou contextuelles préalablement enregistrées :
   > *"Natacha, qui est Thierry Vieil ?"*

4. **Suivre l'actualité**
   Natacha interroge périodiquement une dizaine de flux RSS et les stocke dans sa base de données locale :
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

&nbsp;

Démonstration :
[![Vidéo de démo](https://img.youtube.com/vi/ivVGWKrNOFM/hqdefault.jpg)](https://www.youtube.com/watch?v=ivVGWKrNOFM)

---

## 🏗️ Architecture du Système

Le projet repose sur une communication distribuée, hybride et sécurisée :

* **MQTT / WSS (Broker centralisé `Mosquitto`) :** Pour la logique de contrôle, le routage des messages, la supervision des services `systemd` et les échanges texte/audio web chiffrés via WebSocket sécurisé (`wss://192.168.1.80:9001`).
* **UDP / GStreamer :** Pour le transport audio basse latence entre les nœuds.

![Gstream sur oreille-natacha](assets/bouche_receveur_final_v_1_0.png)

### Les Piliers du Cluster

* **L'Oreille (Transcription) :** Capture audio et conversion STT (Speech-To-Text) via `medium-Whisper`.
  ![Oreille Natacha](assets/oreille_natacha_v_1_30.png)
* **Le Cerveau (Inférence) :** LLM local (`llama.cpp`) pour le raisonnement, la gestion des commandes et la mémoire vectorielle `ChromaDB`.
* **La Bouche (Synthèse Vocale) :** `XTTS v2` sous PyTorch/CUDA pour une synthèse vocale ultra-réaliste avec clonage de voix, sortie audio physique et diffusion vers le Dashboard.
* **Natacha - Dashboard (HTTPS) :** Interface web sécurisée (`https://192.168.1.80:8090`) de supervision et de contrôle en temps réel des nœuds (`start` / `stop` / `restart` des services `systemd`), de suivi des flux MQTT et d'interaction vocale locale via navigateur (PC & mobile).
  ![Nouveau Natacha Dashboard](assets/dashboard-natacha2.png)
* **Serveur de Communication, Savoir & Maintenance (`mqtt-kiwix`) :** Nœud hébergeant le broker MQTT/WSS (`Mosquitto`), le serveur de connaissances hors-ligne (`Kiwix`), le cache de paquets (`apt-cacher-ng`) et l'orchestration `Ansible`.

&nbsp;

## 🚀 Compatibilité Matérielle (Multi-Backend)

Le projet exploite les accélérateurs matériels disponibles sur chaque machine :

| Hardware | Backend Accelerators | Utilisation Optimale |
| :--- | :--- | :--- |
| **Intel ULTRA** | Core Ultra 9 185H / 32 Go RAM DDR5 (2x 16 Go 5600 MHz) | Cerveau (Inférence LLM ultra-rapide `llama.cpp`) |
| **Intel Core** | Intel Core i5 14th gen (AVX-512) / 32 Go RAM | Oreille (`medium-Whisper` STT) |
| **Intel Core** | Intel Core i9 / GPU NVIDIA CUDA | Bouche (`XTTS v2` - Synthèse Vocale) |
| **AMD Ryzen** | Ryzen 5 / 7 / 16 à 32 Go RAM | Hub `mqtt-kiwix` (Mosquitto WSS, Kiwix ZIM, Dashboard HTTPS & Ansible) |

&nbsp;

# 🛠️ Installation & Déploiement

## 📋 Prérequis Système

Le projet Natacha est développé et optimisé pour **Ubuntu 24.04 / 26.04 LTS**. L'utilisation de ces versions garantit la stabilité des flux audio, le support de la reconnaissance vocale locale dans les navigateurs modernes et la gestion propre des environnements Conda.

## 🚀 Installation Rapide (Recommandé)

Si votre système est prêt, vous pouvez installer automatiquement le module de votre choix (L'oreille, Le cerveau, La bouche ou Le Hub) grâce au script d'installation unifié. Ce script crée l'environnement Conda, installe les dépendances avec `pip` et configure le service `systemd`.

```bash
# 1. Cloner le dépôt dans le dossier Natacha-Project
git clone [https://github.com/TVIEIL/Projet-Natacha-V2.git](https://github.com/TVIEIL/Projet-Natacha-V2.git) Natacha-Project

# 2. Accéder au dossier
cd ~/Natacha-Project

# 3. Rendre le script exécutable et lancer l'installation
chmod +x install.sh
./install.sh
