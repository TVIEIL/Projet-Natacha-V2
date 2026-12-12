#!/usr/bin/env bash
set -euo pipefail

# --- CONFIGURATION ---
NAS_IP="192.168.1.130"
MOUNT_POINT="/mnt/nas"
HOST_NAME="$(hostname -s)"
DEST_DIR="${MOUNT_POINT}/backups/config/${HOST_NAME}"
TMP_STAGE="/tmp/config_backup_${HOST_NAME}_$$"
HASH_FILE="${DEST_DIR}/.last_config_sha256"
RETENTION_DAYS=45
LOG_TAG="natacha-backup-config"

log() {
    logger -t "$LOG_TAG" "$1"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$HOST_NAME] $1"
}

cleanup() {
    rm -rf "$TMP_STAGE"
}
trap cleanup EXIT

# 1. Vérification réseau et NFS non bloquante
if ! ping -c 1 -W 1 "$NAS_IP" >/dev/null 2>&1; then
    log "NAS ($NAS_IP) injoignable. Sauvegarde reportée."
    exit 0
fi

if ! timeout 2 bash -c "</dev/tcp/${NAS_IP}/2049" 2>/dev/null; then
    log "Port NFS fermé sur $NAS_IP. Sauvegarde reportée."
    exit 0
fi

if ! timeout 3 grep -qs " ${MOUNT_POINT} nfs" /proc/mounts; then
    timeout 5 sudo mount "${MOUNT_POINT}" 2>/dev/null || {
        log "Échec montage NFS. Abandon propre."
        exit 0
    }
fi

if ! timeout 3 mkdir -p "${DEST_DIR}" 2>/dev/null; then
    log "Répertoire ${DEST_DIR} non réactif. Abandon propre."
    exit 0
fi

# 2. Collecte propre du code et des configurations du nœud
mkdir -p "${TMP_STAGE}/home_vieil" "${TMP_STAGE}/system"

# Dossiers projets dans /home/vieil (en excluant poids lourds et caches)
for dir in Natacha-Project Projet-Natacha-V2 NatachaMouth-XTTS-V2 RadioTranscribe-Store Watcher-1420 RTL-SDR-hi-web pluto-hi-monitor; do
    if [ -d "/home/vieil/${dir}" ]; then
        rsync -a \
            --exclude='memoire_chroma/' \
            --exclude='__pycache__/' \
            --exclude='*.pyc' \
            --exclude='.git/' \
            --exclude='venv/' \
            --exclude='.venv/' \
            --exclude='*.gguf' \
            --exclude='*.safetensors' \
            --exclude='*.bin' \
            --exclude='*.pt' \
            --exclude='*.pth' \
            --exclude='*.wav' \
            --exclude='*.mp3' \
            "/home/vieil/${dir}" "${TMP_STAGE}/home_vieil/"
    fi
done

# Fichiers cachés / configs utilisateur utiles (.env, systemd user, bashrc, cron)
[ -d "/home/vieil/.config/systemd/user" ] && cp -a "/home/vieil/.config/systemd/user" "${TMP_STAGE}/home_vieil/systemd_user"
[ -f "/home/vieil/.bashrc" ] && cp -a "/home/vieil/.bashrc" "${TMP_STAGE}/home_vieil/"
[ -f "/home/vieil/natacha_context_backup.json" ] && cp -a "/home/vieil/natacha_context_backup.json" "${TMP_STAGE}/home_vieil/"
crontab -l > "${TMP_STAGE}/home_vieil/crontab_vieil.txt" 2>/dev/null || true

# Configurations système clés (fstab, services systemd locaux, réseau)
[ -f "/etc/fstab" ] && cp -a "/etc/fstab" "${TMP_STAGE}/system/"
ls /etc/systemd/system/*.service /etc/systemd/system/*.timer 2>/dev/null | xargs -r cp -t "${TMP_STAGE}/system/" 2>/dev/null || true

# 3. Calcul de l'empreinte globale des fichiers collectés
CURRENT_HASH=$(find "$TMP_STAGE" -type f -exec sha256sum {} + | sort | sha256sum | awk '{print $1}')
PREVIOUS_HASH=$(timeout 3 cat "$HASH_FILE" 2>/dev/null || echo "")

if [ "$CURRENT_HASH" = "$PREVIOUS_HASH" ]; then
    log "Aucune modification de code ou de configuration détectée. Pas d'archive créée."
    exit 0
fi

# 4. Compression Zstandard et transfert atomique
STAMP=$(date '+%Y%m%d_%H%M%S')
ARCHIVE_NAME="config_${HOST_NAME}_${STAMP}.tar.zst"
LOCAL_ARCHIVE="/tmp/${ARCHIVE_NAME}"

tar -I 'zstd -T0 -3' -cf "$LOCAL_ARCHIVE" -C "$TMP_STAGE" .

if timeout 30 cp "$LOCAL_ARCHIVE" "${DEST_DIR}/${ARCHIVE_NAME}.tmp" && \
   timeout 5 mv "${DEST_DIR}/${ARCHIVE_NAME}.tmp" "${DEST_DIR}/${ARCHIVE_NAME}"; then
    rm -f "$LOCAL_ARCHIVE"
    echo "$CURRENT_HASH" > "$HASH_FILE"
    ln -sfn "$ARCHIVE_NAME" "${DEST_DIR}/latest.tar.zst"
    log "Sauvegarde réussie : ${DEST_DIR}/${ARCHIVE_NAME} ($(du -h "${DEST_DIR}/${ARCHIVE_NAME}" | cut -f1))"
else
    rm -f "$LOCAL_ARCHIVE" "${DEST_DIR}/${ARCHIVE_NAME}.tmp" 2>/dev/null || true
    log "Échec écriture sur le NAS."
    exit 0
fi

# 5. Rotation : garder au moins 10 versions, purger au-delà de 45 jours
timeout 10 bash -c "
    cd '${DEST_DIR}' || exit 0
    ls -1t config_${HOST_NAME}_*.tar.zst 2>/dev/null | tail -n +11 | while read -r f; do
        find \"\$f\" -mtime +${RETENTION_DAYS} -delete 2>/dev/null || true
    done
"
