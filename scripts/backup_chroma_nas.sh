#!/usr/bin/env bash
set -euo pipefail

# --- CONFIGURATION ---
NAS_IP="192.168.1.130"
NAS_EXPORT="/srv/nas"
MOUNT_POINT="/mnt/nas"
DEST_DIR="${MOUNT_POINT}/backups/chroma"
CHROMA_SRC="/home/vieil/Natacha-Project/modules/brain/memoire_chroma"
TMP_STAGE="/tmp/chroma_backup_stage_$$"
HASH_FILE="${DEST_DIR}/.last_backup_sha256"
RETENTION_DAYS=30
LOG_TAG="natacha-backup-chroma"

log() {
    logger -t "$LOG_TAG" "$1"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1"
}

cleanup() {
    rm -rf "$TMP_STAGE"
}
trap cleanup EXIT

# 1. Vérification réseau rapide et non bloquante (1 ping, timeout 1s + port NFS 2049)
if ! ping -c 1 -W 1 "$NAS_IP" >/dev/null 2>&1; then
    log "NAS ($NAS_IP) injoignable (éteint ou hors réseau). Sauvegarde reportée sans erreur."
    exit 0
fi

if ! timeout 2 bash -c "</dev/tcp/${NAS_IP}/2049" 2>/dev/null; then
    log "Port NFS (2049) fermé sur $NAS_IP. Sauvegarde reportée."
    exit 0
fi

# 2. Vérifier que le montage NFS répond avec un timeout strict (évite tout blocage I/O)
if ! timeout 3 grep -qs " ${MOUNT_POINT} nfs" /proc/mounts; then
    log "Montage NFS absent sur ${MOUNT_POINT}, tentative de montage..."
    if ! timeout 5 sudo mount "${MOUNT_POINT}" 2>/dev/null; then
        log "Échec du montage NFS dans le délai imparti. Abandon propre."
        exit 0
    fi
fi

if ! timeout 3 mkdir -p "${DEST_DIR}" 2>/dev/null; then
    log "Répertoire ${DEST_DIR} non réactif (stale NFS). Abandon propre."
    exit 0
fi

# 3. Vérifier l'existence de la source ChromaDB
if [ ! -d "$CHROMA_SRC" ]; then
    log "ERREUR : Source ChromaDB introuvable (${CHROMA_SRC})."
    exit 1
fi

# 4. Création d'un cliché cohérent à chaud (SQLite online backup + segments vectoriels)
mkdir -p "$TMP_STAGE/memoire_chroma"

if [ -f "${CHROMA_SRC}/chroma.sqlite3" ]; then
    if command -v sqlite3 >/dev/null 2>&1; then
        sqlite3 "${CHROMA_SRC}/chroma.sqlite3" ".backup '${TMP_STAGE}/memoire_chroma/chroma.sqlite3'"
    else
        cp -a "${CHROMA_SRC}/chroma.sqlite3" "${TMP_STAGE}/memoire_chroma/"
    fi
fi

# Copier les sous-répertoires d'index vectoriels (UUIDs) sans re-copier les fichiers sqlite temporaires (-wal/-shm)
rsync -a --exclude='chroma.sqlite3*' "${CHROMA_SRC}/" "${TMP_STAGE}/memoire_chroma/"

# 5. Empreinte intelligente : ne sauvegarder que si le contenu a changé
CURRENT_HASH=$({ sqlite3 "$TMP_STAGE/memoire_chroma/chroma.sqlite3" ".dump" 2>/dev/null; find "$TMP_STAGE/memoire_chroma" -type f ! -name "chroma.sqlite3*" -exec sha256sum {} + | sort; } | sha256sum | awk '{print $1}')
PREVIOUS_HASH=$(timeout 3 cat "$HASH_FILE" 2>/dev/null || echo "")

if [ "$CURRENT_HASH" = "$PREVIOUS_HASH" ]; then
    log "Aucun changement détecté dans ChromaDB (SHA256 identique). Pas de nouvelle archive créée."
    exit 0
fi

# 6. Compression Zstandard et transfert atomique (fichier .tmp renommé à la fin)
STAMP=$(date '+%Y%m%d_%H%M%S')
ARCHIVE_NAME="chroma_cerveau_${STAMP}.tar.zst"
LOCAL_ARCHIVE="${TMP_STAGE}/${ARCHIVE_NAME}"

tar -I 'zstd -T0 -3' -cf "$LOCAL_ARCHIVE" -C "$TMP_STAGE" memoire_chroma

if timeout 30 cp "$LOCAL_ARCHIVE" "${DEST_DIR}/${ARCHIVE_NAME}.tmp" && \
   timeout 5 mv "${DEST_DIR}/${ARCHIVE_NAME}.tmp" "${DEST_DIR}/${ARCHIVE_NAME}"; then
    echo "$CURRENT_HASH" > "$HASH_FILE"
    # Lien symbolique vers la dernière sauvegarde valide
    ln -sfn "$ARCHIVE_NAME" "${DEST_DIR}/latest.tar.zst"
    log "Sauvegarde réussie : ${DEST_DIR}/${ARCHIVE_NAME} ($(du -h "$LOCAL_ARCHIVE" | cut -f1))"
else
    rm -f "${DEST_DIR}/${ARCHIVE_NAME}.tmp" 2>/dev/null || true
    log "Échec ou timeout lors de l'écriture sur le NAS."
    exit 0
fi

# 7. Rotation : conserver au minimum les 5 dernières archives, et purger celles de plus de 30 jours
timeout 10 bash -c "
    cd '${DEST_DIR}' || exit 0
    ls -1t chroma_cerveau_*.tar.zst 2>/dev/null | tail -n +6 | while read -r f; do
        find \"\$f\" -mtime +${RETENTION_DAYS} -delete 2>/dev/null || true
    done
"
