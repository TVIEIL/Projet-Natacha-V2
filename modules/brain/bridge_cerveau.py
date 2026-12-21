#!/usr/bin/env python3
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

# ==============================================================================
# PROJET NATACHA - MODULE CERVEAU NATACHA
# ==============================================================================

# ==============================================================================
# PROJET : NATACHA - Assistant IA Distribué & Autonome
# VERSION : 33.15 
# AUTEUR : Thierry VIEIL
# DATE : 20 Décembre 2026
# ENVIRONNEMENT : Ubuntu / Python 3 (Cerveau Central)
# MATÉRIEL : core ultra 9 
# ==============================================================================

import json, time, requests, chromadb, threading, re, locale
import os  
from datetime import datetime
from chromadb.utils import embedding_functions
import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
import socket
import queue
from concurrent.futures import ThreadPoolExecutor
import random
from dotenv import load_dotenv, set_key
import urllib.parse  # Utile pour nettoyer la question
import html 
from pathlib import Path
from collections import deque
import uuid

CONTEXT_FILE = os.path.expanduser("~/natacha_context_backup.json")

OEIL_ACTIF = False

# 1. On définit un identifiant "Secret" (on pourrait le mettre dans .env)
INDICATIF_MAITRE = "F4HRB"
PRENOM_MAITRE = "Thierry"
NOM_MAITRE = "Vieil"

try:
    from table_caracteres_legacy import convertir_table_legacy
except ImportError:
    import html as _html
    def convertir_table_legacy(texte: str, strip_rss: bool = True) -> str:
        return _html.unescape(texte or '')



# ==============================================================================
# 2. INITIALISATION ET SANTÉ
# ==============================================================================
def verifier_sante_systeme():
    config = {
        "Kiwix (Savoir)": (KIWIX_URL.split("//")[1].split(":")[0], int(KIWIX_URL.split(":")[-1])),
        "MQTT (Reseau)": (BROKER, 1883),
    }
    rapport = {}
    print("🔍 DIAGNOSTIC SYSTÈME EN COURS...")
    for service, (ip, port) in config.items():
        succes = False
        for essai in range(3):
            try:
                with socket.create_connection((ip, port), timeout=2):
                    rapport[service] = "OK ✅ "
                    succes = True
                    break
            except:
                if essai < 2: time.sleep(5)
        if not succes: rapport[service] = "HORS LIGNE ❌ "
    return rapport


def verifier_identite(texte_a_verifier):
    # On met tout en majuscules ET on supprime tous les espaces
    signal_propre = texte_a_verifier.upper().replace(" ", "").replace("-", "")
    
    if "F4HRB" in signal_propre:
        return True
    return False

# ==============================================================================
# 1. GESTION DYNAMIQUE DE LA CONFIGURATION (.env)
# ==============================================================================
def charger_ou_creer_env(chemin_complet):
    if not os.path.exists(chemin_complet):
        print(f"📁 Création du fichier .env à : {chemin_complet}")
        with open(chemin_complet, "w") as f:
            f.write("# CONFIGURATION NATACHA - CERVEAU\n")
            f.write("BROKER_IP=127.0.0.1\n")
            f.write("LLAMA_SERVER_URL=http://127.0.0.1:8000/v1/chat/completions\n")
            f.write("KIWIX_URL=http://192.168.1.80:8080\n")
            f.write("CHROMA_PATH=./memoire_chroma\n")
        print("✅ Fichier .env créé. Adaptez les IPs si nécessaire.")
    

# 1. On trouve d'abord le chemin (On trace le circuit)
base_path = Path(__file__).resolve().parent
env_path = base_path / ".env"

# 2. On vérifie/crée le fichier (On pose le composant)
charger_ou_creer_env(env_path)
    
# 3. On charge les données dans le script (On met sous tension)
load_dotenv(dotenv_path=env_path)

# --- CONFIGURATION (Pilotée par le .env) ---
BROKER = os.getenv("BROKER_IP", "127.0.0.1")
URL_SERVEUR = os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8000/v1/chat/completions")
KIWIX_URL = os.getenv("KIWIX_URL", "http://192.168.1.100:8080")
CHROMA_DIR = os.getenv("CHROMA_PATH", "./memoire_chroma")
URL_SLOTS = URL_SERVEUR.replace("/v1/chat/completions", "/slots/0?action=release")

TOPIC_QUESTION, TOPIC_REPONSE = "natacha/question", "natacha/reponse"
TOPIC_APPRENDRE, TOPIC_RAZ = "natacha/apprendre", "natacha/raz_memoire"
TOPIC_OEIL_DETECTION = "natacha/oeil_detection"

# File d'attente pour les questions
file_questions = queue.Queue(maxsize=10)

# ==============================================================================
# 2. INITIALISATION DES COMPOSANTS
# ==============================================================================
try: 
    locale.setlocale(locale.LC_TIME, "fr_FR.utf8")
except: 
    pass

verrou_natacha = threading.Lock()
chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
emb_fn = embedding_functions.DefaultEmbeddingFunction()
coll_rel = chroma_client.get_or_create_collection(name="natacha_relation", embedding_function=emb_fn)
coll_exp = chroma_client.get_or_create_collection(name="natacha_expertise", embedding_function=emb_fn)

# Au démarrage : restaurer le contexte sauvegardé s'il existe
def charger_contexte():
    if os.path.exists(CONTEXT_FILE):
        try:
            with open(CONTEXT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                propres = purger_historique_entries(data)
                print(f"  [CTX] Contexte restauré ({len(propres)}/{len(data)} messages).")
                return deque(propres, maxlen=MAX_HISTORIQUE_MSGS)
        except Exception as e:
            print(f"  [CTX] Erreur lecture contexte : {e}")
    return deque(maxlen=20)

def sauvegarder_contexte(historique):
    try:
        with open(CONTEXT_FILE, "w", encoding="utf-8") as f:
            propres = purger_historique_entries(list(historique))
            json.dump(propres, f, ensure_ascii=False, indent=2)
        print(f"  [CTX] Contexte sauvegardé ({len(historique)} messages).")
        return True
    except Exception as e:
        print(f"  [CTX] Erreur sauvegarde contexte : {e}")
        return False

MAX_HISTORIQUE_MSGS = 8

SALAMALECKS_RE = re.compile(
    r"^\s*(?:na(?:tacha)?\s*:\s*)?"
    r"(?:salut|bonjour|bonsoir|coucou|hello|bien\s+s[ûu]r|d'accord|volontiers|avec\s+plaisir)(?:\s+thierry)?\s*[!.,-]?\s*"
    r"(?:c'est moi,?\s*natacha|je suis natacha|assistante ia|ravie de discuter|que veux-tu savoir|comment puis-je t'aider|si tu veux en savoir plus)",
    re.IGNORECASE | re.DOTALL,
)

# === NATACHA_PATCH_V3 ===
_RE_BIO_TIERS = re.compile(r"^\s*(qui est|c'est qui|présente|biographie de)\b", re.IGNORECASE)
_RE_DEMANDE_SAVOIR = re.compile(
    r"^\s*(lis[- ]moi|lit[- ]moi|résume|explique|définis|qu'est[- ]ce que|kiwix|wikip[eé]dia)\b",
    re.IGNORECASE,
)
_RE_DEMANDE_PERSO = re.compile(
    r"\b(mon|ma|mes|moi|je|thierry|vieil|f4hrb|famille|frère|frere|père|pere|mère|mere|naissance|anniversaire)\b",
    re.IGNORECASE,
)
_PREF_SALUT_RE = re.compile(
    r"^(?:na(?:tacha)?\s*:\s*)?"
    r"(?:salut|bonjour|bonsoir|coucou|hello)(?:\s+thierry)?\s*[!.,-]?\s*"
    r"(?:c'est moi,?\s*natacha[^.!?\n]*[.!?]\s*)?"
    r"(?:je suis natacha[^.!?\n]*[.!?]\s*)?"
    r"(?:ton assistante ia[^.!?\n]*[.!?]\s*)?"
    r"(?:si tu veux en savoir plus[^.!?\n]*[.!?]\s*)?",
    re.IGNORECASE,
)

def doit_charger_perso(question: str, est_question_perso: bool, veut_wiki: bool, veut_chercher_news: bool) -> bool:
    q = (question or "").strip()
    if _RE_BIO_TIERS.search(q) and (est_question_perso or _RE_DEMANDE_PERSO.search(q)):
        return True
    if _RE_DEMANDE_SAVOIR.search(q) and not _RE_DEMANDE_PERSO.search(q):
        return False
    if veut_wiki and not _RE_DEMANDE_PERSO.search(q):
        return False
    if veut_chercher_news and not _RE_DEMANDE_PERSO.search(q):
        return False
    return bool(est_question_perso)

_SALUT_LIGNE_RE = re.compile(
    r"^(?:na(?:tacha)?\s*:\s*)?(?:salut|bonjour|bonsoir|coucou|hello)\b[^\n]*$",
    re.IGNORECASE | re.MULTILINE,
)

def couper_intro_parasite(texte: str, question: str) -> str:
    s = (texte or "").strip()
    if not s:
        return s
    if re.search(r"\b(qui es-tu|tu es qui|présente-toi)\b", (question or "").lower()):
        return s
    s2 = _PREF_SALUT_RE.sub("", s).strip()
    s2 = _SALUT_LIGNE_RE.sub("", s2).strip()
    return s2 or s

_SALUT_BLOQUE_RE = re.compile(
    r"^(?:na(?:tacha)?\s*:\s*)?"
    r"(?:"
        r"(?:salut|bonjour|bonsoir|coucou|hello)\b[^.!?\n]*[.!?]?\s*"
        r"|(?:bien s[ûu]r|d'accord|volontiers|pas de souci|avec plaisir)[^.!?\n]*[.!?]\s*"
        r"|tu veux en savoir plus[^.!?\n]*[.!?]\s*"
        r"|pas de probl[eè]me, je suis l[àa][^.!?\n]*[.!?]?\s*"
        r"|je suis l[àa] pour [çc]a[^.!?\n]*[.!?]?\s*"
        r"|ravie de discuter[^.!?\n]*[.!?]?\s*"
        r"|comment puis-je t'aider[^.!?\n]*[.!?]?\s*"
    r")+",
    re.IGNORECASE,
)

# === NATACHA_AMORCE_FINALE ===
_AMORCE_FINALE_RE = re.compile(
    r"^(?:na(?:tacha)?\s*:\s*)?"
    r"(?:"
        r"(?:salut|bonjour|bonsoir|coucou|hello)\b[^.!\n]*[.!]?\s*"
        r"|(?:bien s[ûu]r|d'accord|volontiers|pas de souci|avec plaisir|ok)[^.!\n]*[.!]\s*"
        r"|tu veux en savoir plus[^.!\n]*[.!]\s*"
        r"|pas de probl[eè]me, je suis l[àa][^.!\n]*[.!]?\s*"
        r"|je suis l[àa] pour [çc]a[^.!\n]*[.!]?\s*"
        r"|ravie de discuter[^.!\n]*[.!]?\s*"
        r"|comment puis-je t'aider[^.!\n]*[.!]?\s*"
    r")+",
    re.IGNORECASE,
)

def nettoyer_reponse_finale(texte: str) -> str:
    s = (texte or "").strip()
    if not s:
        return ""
    for _ in range(3):
        s2 = _AMORCE_FINALE_RE.sub("", s).lstrip(" .!?,:-").strip()
        if s2 == s:
            break
        s = s2
    s = _OUTRO_FINALE_RE.sub("", s).strip()
    return s
_OUTRO_FINALE_RE = re.compile(
    r"(?:\s*\n+\s*)?(?:j'esp[eè]re que [çc]a r[eé]pond[^.!\n]*[.!]|si tu as d'autres questions[^.!\n]*[.!]|n'h[eé]site pas [àa][^.!\n]*[.!]|je reste [àa] ta disposition[^.!\n]*[.!])(?:\s+[^.!\n]*[.!])?\s*$",
    re.IGNORECASE,
)
# === END NATACHA_AMORCE_FINALE ===

def publier_reponse_vocal(client_mqtt, texte: str, question: str, est_premier_envoi: bool) -> bool:
    t = (texte or "").strip()
    if not t:
        return False
    if est_premier_envoi:
        t = couper_intro_parasite(t, question)
        if not t:
            return False
        t = _SALUT_BLOQUE_RE.sub("", t).lstrip(" .!?,:-").strip()
        if not t:
            return False
    client_mqtt.publish(TOPIC_REPONSE, nettoyer_reponse_finale(nettoyer_tour("assistant", t)))
    return True

# === END NATACHA_PATCH_V3 ===

def est_salamaleck(texte: str) -> bool:
    return bool(SALAMALECKS_RE.search((texte or "").strip()))

def nettoyer_tour(role: str, contenu: str) -> str:
    texte = (contenu or "").strip()
    if role == "assistant":
        texte = re.sub(r"^\s*(?:na(?:tacha)?\s*:\s*)+", "", texte, flags=re.IGNORECASE)
    return texte.strip()

def purger_historique_entries(entries: list) -> list[dict]:
    propres = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role not in ("user", "assistant"):
            continue
        contenu = nettoyer_tour(role, str(item.get("content", "")))
        if not contenu:
            continue
        if role == "assistant" and est_salamaleck(contenu):
            if propres and propres[-1]["role"] == "user":
                propres.pop()
            continue
        propres.append({"role": role, "content": contenu})
    return propres[-MAX_HISTORIQUE_MSGS:]

def ajouter_historique(historique, role: str, contenu: str, max_msgs: int = MAX_HISTORIQUE_MSGS) -> bool:
    texte = nettoyer_tour(role, contenu)
    if not texte:
        return False
    if role == "assistant" and est_salamaleck(texte):
        print("  [CTX] Salamaleck ignoré à l'enregistrement.")
        return False
    historique.append({"role": role, "content": texte})
    while len(historique) > max_msgs:
        historique.popleft()
    return True

historique_chat = charger_contexte()

# ==============================================================================
# 3. FONCTIONS OUTILS ET DIAGNOSTIC
# ==============================================================================
def obtenir_intro_naturelle():
    tournures = [
        "Alors, concernant ta question :",
        "Écoute, j'ai regardé ça pour toi :",
        "C'est une question intéressante ! Voilà ce que je sais :",
        "D'après mes informations  :",
        "Pour répondre à ta demande :",
        "Alors, sur ce point précis :",
        "Tiens, voici ce que j'ai trouvé :",
        "Je me suis penchée sur la question, et voilà le résultat de mon analyse :",
        "Pas de souci, on fait le tour du sujet ensemble. Voilà les détails :",
        "C'est tout à fait dans mes cordes ! Laisse-moi te détailler ça :",
        "Après avoir mouliné les infos, voici ce que j'ai pu extraire :",
        "Tout de suite! Voici les points clés dont je dispose :",
        "J'ai compilé tout ça pour toi, jette un œil :",
        "C'est un excellent point ! Voilà la situation sous cet angle :",
        ""
    ]
    return random.choice(tournures)


def extraire_connaissance_wiki(question):
    global KIWIX_URL
    
    # --- CONFIGURATION DU SAVOIR ---
    NOM_LIVRE_KIWIX = "wikipedia_fr_physics_maxi_2026-04"
    
    q_propre = re.sub(r'[^\w\s]', ' ', question.lower())
    mots = [m for m in q_propre.split() if len(m) > 2]
    stop_words = {
        "natacha", "wiki", "kiwix", "cherche", "recherche", "article", "page",
        "lit", "lis", "lire", "stp", "plaît", "plait", "merci", "bonjour", "salut",
        "sur", "moi", "peux", "peux-tu", "dire", "donne", "explique", "parle",
        "raconte", "résume", "resume", "quel", "quelle", "quels", "quelles",
        "quand", "comment", "pourquoi", "quoi", "est", "sont", "une", "des",
        "les", "aux", "dans", "avec", "pour", "par", "que", "qui", "elle", "lui"
    }
    mots_filtres = [m for m in mots if m not in stop_words]
    recherche = " ".join(mots_filtres[:3]) if mots_filtres else question
    
    try:
        search_url = f"{KIWIX_URL}/search?content={NOM_LIVRE_KIWIX}&pattern={urllib.parse.quote(recherche)}"
        res_search = requests.get(search_url, timeout=5)
        
        # 1. On cherche d'abord avec le nom du livre précis
        liens = re.findall(r'href=["\'](/content/' + NOM_LIVRE_KIWIX + r'/[^"\']+)["\']', res_search.text)

        # 2. Si ça ne donne rien, on élargit
        if not liens:
            liens = re.findall(r'href=["\'](/content/[^"\']+)["\']', res_search.text)

        # 3. Sécurité : On vérifie si on a trouvé AU MOINS un lien avant de tenter le get
        if not liens:
            return ""

        res_article = requests.get(f"{KIWIX_URL}{liens[0]}", timeout=5)
        res_article.encoding = 'utf-8'
        
        # --- FILTRE PASSE-HAUT (Nettoyage radical) ---
        texte = html.unescape(res_article.text)
        texte = re.sub(r'<script.*?>.*?</script>', '', texte, flags=re.DOTALL)
        texte = re.sub(r'<style.*?>.*?</style>', '', texte, flags=re.DOTALL)
        texte = re.sub(r'<.*?>', ' ', texte)
        
        texte = re.sub(r'\[.*?\]', '', texte)
        texte = re.sub(r'\{.*?\}', '', texte)
        texte = re.sub(r'[\(\[].*?[\)\]]', '', texte)
        
        texte = "".join([c for c in texte if c.isalnum() or c in " .,'?!:;éàèêîôûç-"])
        texte = re.sub(r'&nbsp;|\bnbsp;\s*', ' ', texte)
        texte = re.sub(r'\bclassreference\b.*?(?=\s[A-ZÉÈ]|\Z)', ' ', texte)
        texte = re.sub(r'\b(?:chap\.|sec\.)\s*\d+(?:\.\d+)?', ' ', texte)
        texte_final = re.sub(r'\s+', ' ', texte).strip()
        texte_final = re.sub(r"\s+(['’])", r"\1", texte_final)
        texte_final = re.sub(r"\s+([.,!?;:])", r"\1", texte_final)
        
        limite = 3500
        if len(texte_final) > limite:
            extrait = texte_final[:limite]
            coupe = max(extrait.rfind(". "), extrait.rfind("! "), extrait.rfind("? "))
            if coupe > 500:
                extrait = extrait[: coupe + 1]
            extrait += " [...]"
        else:
            extrait = texte_final

        return f"DONNÉES WIKI SUR {recherche.upper()} :\n{extrait}"

    except Exception as e:
        return ""


# ==============================================================================
# 4. LOGIQUE MÉTIER ET TRAITEMENT
# ==============================================================================
def traiter_question(question, client_mqtt):
    global KIWIX_OK
    print(f"\r\nInterlocuteur : {question}")
    print("  [Step 1] Début du traitement parallélisé...")

    is_authenticated = verifier_identite(question)

    # --- 1. INITIALISATION ---
    savoir_physique = ""
    souvenirs_perso = ""
    contexte_actualites = ""
    futur_wiki = None

    #q_low = question.lower()
    q_low = (question or "").lower()

    # --- BYPASS DES PHRASES DE COURTOISIE ---
    if "?" not in q_low and len(q_low.split()) <= 4 and any(mot in q_low for mot in ["merci", "revoir", "bonne nuit"]):
        reponses_merci = [
            "De rien ! C'est toujours un plaisir de t'aider.",
            "Avec plaisir ! Dis-moi si tu as besoin d'autre chose.",
            "Pas de quoi, mon ami ! Je reste à l'écoute.",
            "À ton service ! C'est ça, la complicité."
        ]
        reponse_directe = random.choice(reponses_merci)
        print("\n", end="", flush=True)
        publier_reponse_vocal(client_mqtt, reponse_directe, question, True)
        print(reponse_directe)
        print("\n\n  [Step 5] Réponse terminée (Bypass Courtoisie).\n")
        return

    # Gestion des dates
    now = datetime.now()
    h_str = now.strftime("%A %d %B %Y à %Hh%M")
    annee_cible = str(now.year)
    match_annee = re.search(r'\b(20[0-9]{2})\b', q_low)
    if match_annee:
        annee_cible = match_annee.group(1)

    date_formatee = annee_cible
    mois_map = {
        "janvier": "01", "février": "02", "mars": "03", "avril": "04", "mai": "05", "juin": "06",
        "juillet": "07", "août": "08", "septembre": "09", "octobre": "10", "novembre": "11", "décembre": "12"
    }
    match_date = re.search(r'(\d{1,2})\s+(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)', q_low)
    if match_date:
        jour = match_date.group(1).zfill(2)
        mois = mois_map.get(match_date.group(2))
        date_formatee = f"{annee_cible}-{mois}-{jour}"

    # --- 2. ARBRE DE DÉCISION (Fusionné sans doublon) ---
    prenom_maitre_str = (str(PRENOM_MAITRE).strip().lower() if PRENOM_MAITRE else "thierry")
    est_le_maitre = is_authenticated or (
        bool(prenom_maitre_str) and re.search(rf"\b{re.escape(prenom_maitre_str)}\b", q_low) is not None
    )

    mots_save = ["enregistre", "mémorise", "souviens"]
    mots_news = ["nouvelles", "neuf", "actu", "actualité", "infos", "news", "journal", "flash"]
    mots_cles_wiki = ["wikipédia", "kiwix", "wiki", "wikipedia"]
    mots_cles_perso = {
        "mon", "mes", "père", "maman", "frère", "famille",
        "indicatif", "métier", "boulot", "travail", "né", "née",
        "naissance", "anniversaire",
    }

    pattern_perso = re.compile(
        r"\b(?:" + "|".join(sorted(map(re.escape, mots_cles_perso), key=len, reverse=True)) + r")\b",
        flags=re.IGNORECASE,
    )
    pattern_wiki = re.compile(
        r"\b(?:" + "|".join(sorted(map(re.escape, mots_cles_wiki), key=len, reverse=True)) + r")\b",
        flags=re.IGNORECASE,
    )

    est_salutation = any(mot in q_low for mot in ["bonjour", "salut", "ça va", "allo", "wesh"])
    veut_memoriser = any(m in q_low for m in mots_save)
    veut_chercher_news = (any(m in q_low for m in mots_news) or ("aujourd'hui" in q_low)) and not est_salutation
    veut_wiki = bool(pattern_wiki.search(q_low)) and not est_salutation

    est_question_perso = bool(pattern_perso.search(q_low)) or (
        bool(prenom_maitre_str) and re.search(rf"\b{re.escape(prenom_maitre_str)}\b", q_low) is not None
    )


    # --- 3. EXÉCUTION DES TÂCHES PARALLÈLES ---
    futur_wiki = None
    _m_perso = pattern_perso.search(q_low)
    if _m_perso:
        print(f"  [DBG PERSO MATCH] {_m_perso.group(0)!r} dans q_low")
    with ThreadPoolExecutor(max_workers=2) as executor:
        charger_perso_now = est_question_perso and doit_charger_perso(question, est_question_perso, veut_wiki, veut_chercher_news)
        futur_souvenirs = executor.submit(emb_fn, [question]) if (charger_perso_now or veut_chercher_news) else None

        if KIWIX_OK and veut_wiki:
            print(f"  [Step 3] Lancement Kiwix pour : {question}")
            futur_wiki = executor.submit(extraire_connaissance_wiki, question)

        q_vec = None
        if futur_souvenirs:
            try:
                q_vec = futur_souvenirs.result(timeout=10)[0]
                print("  [OK] Vecteur mémoire généré.")
            except Exception as e:
                print(f"⚠️ Erreur Embedding : {e}")

        if futur_wiki:
            try:
                savoir_physique = futur_wiki.result(timeout=15)
                if savoir_physique:
                    print(f"  [OK] Savoir Kiwix reçu ({len(savoir_physique)} chars).\n")
            except Exception as e:
                print(f"⚠️ Erreur Kiwix : {e}")

    # --- 4. INTERROGATION SÉLECTIVE DE CHROMADB ---
    if q_vec is not None and charger_perso_now:
        try:
            res_rel = coll_rel.query(query_embeddings=[q_vec], n_results=5)
            if res_rel['documents'] and res_rel['documents'][0]:
                souvenirs_perso = "\n".join([str(d) for d in res_rel['documents'][0] if d])

            mots_famille = ["frère", "frere", "mère", "mere", "père", "pere", "maman", "papa", "famille", "parents", "né", "née", "naissance", "anniversaire"]
            annees_question = re.findall(r'\b(19[0-9]{2}|20[0-9]{2})\b', q_low)
            if any(f in q_low for f in mots_famille) or prenom_maitre_str in q_low or annees_question:
                toutes_les_news_rel = coll_rel.get()
                mots_cibles = [m for m in (mots_famille + ["laurent", "claudine", "aimé", prenom_maitre_str, (INDICATIF_MAITRE or "").strip().lower()] + annees_question) if m]
                secours_famille = [
                    str(doc) for doc in toutes_les_news_rel['documents']
                    if doc and any(mot in str(doc).lower() for mot in mots_cibles)
                ]
                if secours_famille:
                    liste_finale = list(set((souvenirs_perso.split("\n") if souvenirs_perso else []) + secours_famille))
                    souvenirs_perso = "\n".join(liste_finale[:15])
                    print(f"  [OK] {len(secours_famille)} souvenirs personnels sécurisés.")
        except Exception as e:
            print(f"⚠️ Erreur Récupération Chroma Perso : {e}")

    if q_vec is not None and veut_chercher_news:
      try:
        res_exp = coll_exp.query(
            query_embeddings=[q_vec],
            n_results=50,
            where_document={"$contains": f"ACTU {date_formatee}"},
        )
        brutes = (
            [str(doc) for doc in res_exp["documents"][0] if doc]
            if res_exp["documents"]
            else []
        )

        if not brutes:
          toutes_les_news = coll_exp.get()
          brutes = [
              str(doc)
              for doc in toutes_les_news["documents"]
              if doc and date_formatee in str(doc)
          ]

        # 1. Nettoyage HTML sur toutes les dépêches candidates
        nettoyees = [
            html.unescape(doc)
            .replace("«", '"')
            .replace("»", '"')
            .replace("’", "'")
            .replace("&#160;", " ")
            for doc in brutes
        ]

        # 2. Déduplication des sujets identiques puis sélection des 5 meilleures uniques
        actualites_filtrees = dedupli_contexte(nettoyees)[:5]

        contexte_actualites = "\n".join(actualites_filtrees)
        if actualites_filtrees:
          print(
              f"  [OK] {len(actualites_filtrees)} news uniques prêtes pour le"
              f" {date_formatee}."
          )
      except Exception as e:
        print(f"⚠️ Erreur Récupération Actus : {e}")
        

    # --- 5. CONFIGURATION DU STYLE ET DU PROMPT (Compatible Mistral-Nemo) ---
    intro = ""
    veut_detail = bool(contexte_actualites) or any(mot in q_low for mot in ["lit", "lis", "détaille", "explique", "wiki", "recherche", "trouve"])
    consigne_longueur = "Développe largement ta réponse en citant les détails des données de référence." if veut_detail else "Sois naturelle,  autorise les développements structurés dès qu'on demande un cours, une comparaison ou une analyse technique ."

    if est_le_maitre:
        role_instruction = (
            f"Question biographique sur {PRENOM_MAITRE} {NOM_MAITRE} ({INDICATIF_MAITRE}). "
            "Réponds à la 3e personne uniquement avec les faits fournis, sans salutation ni autoprésentation."
            if _RE_BIO_TIERS.search(question or "") else
            f"STATUT : MAÎTRE RECONNU. Tu parles à ton créateur {PRENOM_MAITRE} {NOM_MAITRE} ({INDICATIF_MAITRE}). "
            "Ne salue jamais sans demande explicite. Tutoiement strict, direct et concis."
        )
    else:
        role_instruction = "Tu parles à un utilisateur. Tutoie-le obligatoirement. Sois décontractée."

    bloc_contexte = ""
    if contexte_actualites:
        bloc_contexte += f"### ACTUALITÉS DU JOUR :\n{contexte_actualites}\n--------------------------\n"
        intro = ""

    if savoir_physique:
        bloc_contexte += f"### DONNÉES DE RÉFÉRENCE (KIWIX) :\n{savoir_physique}\n--------------------------\n"
        intro = ""
    elif veut_wiki:
        bloc_contexte += "NOTE KIWIX : Aucun article correspondant n'a été trouvé dans l'encyclopédie locale. Dis simplement que tu n'as pas trouvé cette page dans Kiwix, sans inventer.\n"

    print(f"  [DBG CHROMA] perso={est_question_perso} charger={charger_perso_now} hit_perso={bool(pattern_perso.search(q_low))} prenom={prenom_maitre_str!r} souvenirs={len(souvenirs_perso)}")
    if souvenirs_perso and est_question_perso and charger_perso_now and not contexte_actualites and not veut_wiki and not savoir_physique:
        bloc_contexte += f"### SOUVENIRS PERSONNELS (CHROMA) :\n{souvenirs_perso}\n--------------------------\n"
        bloc_contexte += "NOTE TECHNIQUE : ChromaDB est ta base de mémoire sémantique contenant les SEULS faits réels sur l'utilisateur.\n"
        bloc_contexte += "- RECHERCHE OBLIGATOIRE : Pour les questions sur la famille, les parents ou les proches de l'utilisateur, utilise UNIQUEMENT les informations écrites dans 'SOUVENIRS PERSONNELS'.\n"
        bloc_contexte += "- ANTI-HALLUCINATION (Périmètre Personnel uniquement) : Si une question porte explicitement sur la vie privée, les préférences, le passé ou les données personnelles de l'utilisateur, et que l'information ou le détail exact n'est pas écrit dans les SOUVENIRS PERSONNELS, réponds STRICTEMENT : \"Je ne m'en souviens pas, peux-tu me le rappeler ?\".\n"
        bloc_contexte += "- PERTINENCE DES SOUVENIRS : N'évoque les informations des 'SOUVENIRS PERSONNELS' que si elles ont un rapport direct avec la question de l'interlocuteur.\n"
        intro = ""

    bloc_visuel = ""
    if OEIL_ACTIF:
        statut_visuel = f"{PRENOM_MAITRE} est devant son établi, il porte un vêtement {oeil_veste} et semble {oeil_emotion}." if oeil_statut == "present" else f"{PRENOM_MAITRE} est absent de son établi."
        bloc_visuel = f"ÉTAT VISUEL : {statut_visuel}\n"

    prompt = (
        f"Tu es Natacha, assistante IA experte et complice. Nous sommes le {h_str}.\n"
        f"{bloc_visuel}"
        f"{bloc_contexte}"
        f"- {role_instruction}\n"
        "Pour toutes les questions sur les sciences, les techniques, la culture, ou de discussions générales, réponds normalement en utilisant tes connaissances globales.\n"
        f"- Conduite : Parle comme une amie. Reste TRÈS naturelle. {consigne_longueur}\n"
    )


    prompt += (
        "- Anti-boucle : ne repose jamais une question déjà posée dans l'historique.\n"
    )

    mots_cours_analyse = [
        "cours",
        "analyse",
        "développe",
        "developpe",
        "explique en détail",
        "histoire complète",
        "biographie", 
        "comparaison", 
        "architecture", 
        "fonctionnement", 
        "tutoriel", 
        "résume tout",
    ]
    est_cours_ou_analyse = any(m in q_low for m in mots_cours_analyse)

    if contexte_actualites:
        prompt += "Résume directement et naturellement les actualités du jour fournies ci-dessus en présentant chaque fait marquant, sans demander à l'utilisateur de choisir un sujet, sans préfixe ni signature.\n"
    elif savoir_physique:
        prefixe_intro = f"Commence directement ta réponse par : {intro} " if intro else ""
        prompt += f"{prefixe_intro}Synthétise et développe clairement les données de référence Kiwix fournies ci-dessus pour répondre à la question. Commence immédiatement par le sujet (interdiction de dire Salut, Bonjour, Bien sûr ou toute formule de conclusion, ne jamais inventer d'usages ou réactions absents des données Kiwix, sans préfixe ni signature).\n"
    elif intro:
        prompt += f"Commence directement ta réponse par : {intro}\n"
    elif est_cours_ou_analyse:
        prompt += "Développe de manière détaillée, structurée et rigoureuse, sans préfixe ni signature.\n"
    else:
        prompt += "Réponds directement à la question, chaleureuse et amicale, sans préfixe ni signature.\n"

    try:
        print("\r\n\r\nPrompt :\r\n" + prompt + "\r\n")
        print("  [Step 4] Envoi au LLM...")

        # Purge préventive de l'historique si on approche des 75% de n_ctx (8192 tokens ~ 22000 chars)
        MAX_CHARS_CTX = 20000
        while len(historique_chat) >= 2 and (len(prompt) + len(question) + sum(len(m["content"]) for m in historique_chat)) > MAX_CHARS_CTX:
            historique_chat.popleft()
            historique_chat.popleft()
            print("  [CTX] Ancien échange purgé pour préserver la fenêtre de contexte.")

        print("\n", end="", flush=True)
        reponse_full, phrase_buf = "", ""
        vocal_envoye = False
        stream_id = uuid.uuid4().hex[:12]
        dans_bloc_code = False
        code_annonce = False

        # Jusqu'à 3 passes automatiques si finish_reason == "length"
        for passe in range(5):
            # --- BEGIN NATACHA PROMPT SESSION ---
            _sess = get_session_state()
            _nick = (_sess.get("nickname") or "").strip()
            _voix = (_sess.get("voix_preset") or "neutre").strip()
            if _nick and _nick.lower() not in ("joueur", "inconnu", "anonyme"):
                prompt = (
                    f"[Session active : l'interlocuteur s'appelle {_nick}. "
                    f"Si on te demande son prénom ou nickname, réponds {_nick}. "
                    f"Préférence vocale : {_voix}. Ne mentionne pas ce tag.]\n"
                    + prompt
                )
            # --- END NATACHA PROMPT SESSION ---
            messages_llm = [{"role": "system", "content": prompt}]
            messages_llm.extend(purger_historique_entries(list(historique_chat)))
            messages_llm.append({"role": "user", "content": question})
            if reponse_full:
                messages_llm.append({"role": "assistant", "content": reponse_full})

            payload = {
                "messages": messages_llm,
                "stream": True,
                "max_tokens": 6144,
                "temperature": 0.6
                }
            
            
            finish_reason = None
            with requests.post(URL_SERVEUR, json=payload, stream=True, timeout=(10, 180)) as r:
                for line in r.iter_lines():
                    if line:
                        line_str = line.decode('utf-8').replace("data: ", "").strip()
                        if line_str == "[DONE]":
                            break
                        try:
                            data_chunk = json.loads(line_str)
                            choice = data_chunk['choices'][0]
                            if choice.get('finish_reason'):
                                finish_reason = choice['finish_reason']
                            token = choice['delta'].get('content', '')
                            if token:
                                reponse_full += token
                                print(token, end="", flush=True)

                                # 1. Diffusion fluide et intacte vers le Dashboard
                                client_mqtt.publish("natacha/dashboard/stream", json.dumps({
                                    "id": stream_id,
                                    "chunk": token,
                                    "done": False
                                }))

                                # 2. Filtrage des blocs ``` pour la synthèse vocale (XTTS)
                                phrase_buf += token
                                while "```" in phrase_buf:
                                    avant, apres = phrase_buf.split("```", 1)
                                    if not dans_bloc_code:
                                        texte_vocal = avant.replace("#", "").strip()
                                        if texte_vocal:
                                            if publier_reponse_vocal(client_mqtt, texte_vocal, question, not vocal_envoye):
                                                vocal_envoye = True
                                        if not code_annonce:
                                            if publier_reponse_vocal(client_mqtt, "Je t'affiche le code directement sur ton tableau de bord.", question, not vocal_envoye):
                                                vocal_envoye = True
                                            code_annonce = True
                                        dans_bloc_code = True
                                    else:
                                        dans_bloc_code = False
                                    phrase_buf = apres

                                if not dans_bloc_code and any(p in token for p in [".", "!", "?", "\n"]):
                                    if "`" not in phrase_buf:
                                        phrase_propre = phrase_buf.replace("#", "").strip()
                                        if phrase_propre:
                                            if publier_reponse_vocal(client_mqtt, phrase_propre, question, not vocal_envoye):
                                                vocal_envoye = True
                                        phrase_buf = ""
                        except Exception:
                            continue

            print(f"\n[DBG FINISH] reason={finish_reason!r} len={len(reponse_full)}", flush=True)
            if finish_reason == "length":
                print(f"\n  [AUTO-CONTINUE] Limite de tokens atteinte (passe {passe+1}/3), purge historique et suite...")
                while len(historique_chat) >= 2:
                    historique_chat.popleft()
                    historique_chat.popleft()
                continue
            break

        # Vider le reliquat vocal hors bloc de code et clôturer le stream Dashboard
        reliquat = phrase_buf.replace("`", "").replace("#", "").strip()
        if reliquat and not dans_bloc_code:
            if publier_reponse_vocal(client_mqtt, reliquat, question, not vocal_envoye):
                                                vocal_envoye = True

        client_mqtt.publish("natacha/dashboard/stream", json.dumps({
            "id": stream_id,
            "chunk": "",
            "done": True
        }))

        print("\n\n  [Step 5] Réponse terminée.\n")
        
        # Mémoriser cet échange dans l'historique glissant et le persister sur disque
        if reponse_full.strip():
            rep_finale_ctx = nettoyer_reponse_finale(reponse_full) if "nettoyer_reponse_finale" in globals() else reponse_full
            rep_propre = nettoyer_reponse_finale(couper_intro_parasite(nettoyer_tour("assistant", reponse_full), question)) if "nettoyer_reponse_finale" in globals() else couper_intro_parasite(nettoyer_tour("assistant", reponse_full), question)
            if not est_salamaleck(rep_propre):
                ajouter_historique(historique_chat, "user", question, max_msgs=MAX_HISTORIQUE_MSGS)
                ajouter_historique(historique_chat, "assistant", rep_propre, max_msgs=MAX_HISTORIQUE_MSGS)
                sauvegarder_contexte(historique_chat)
            else:
                print("  [CTX] Réponse d'accueil/salamaleck non ajoutée à l'historique.")
            
        # Sauvegarde en mémoire si demandé
        if veut_memoriser:
            info = question
            for t in mots_save:
                info = re.compile(re.escape(t), re.IGNORECASE).sub("", info).strip()
            if len(info) > 3:
                coll_rel.add(documents=[convertir_table_legacy(info)] if isinstance(info, str) else [convertir_table_legacy(x) for x in info], ids=[f"rel_{int(time.time())}"])
                print(f"💾 Info mémorisée : {info}")

    except Exception as e:
        print(f"❌ Erreur critique LLM : {e}")

def _mots_cles(texte: str) -> set[str]:
  # Garde uniquement les mots significatifs (> 4 lettres, sans ponctuation)
  return {m for m in re.findall(r"\b[a-zà-ÿ]{5,}\b", texte.lower())}


def dedupli_contexte(
    articles: list[str], seuil_similarite: float = 0.40
) -> list[str]:
  """Élimine les dépêches qui traitent du même sujet (ex: Serbie / explosion / deuil)."""
  retenus = []
  signatures = []

  for art in articles:
    mots = _mots_cles(art)
    if not mots:
      continue

    est_doublon = False
    for sig in signatures:
      intersection = len(mots & sig)
      union = len(mots | sig)
      if union > 0 and (intersection / union) >= seuil_similarite:
        est_doublon = True
        break

    if not est_doublon:
      retenus.append(art)
      signatures.append(mots)

  return retenus


# ==============================================================================
# 5. WORKER ET MQTT
# ==============================================================================
def worker_natacha():
    while True:
        try:
            type_action, donnee = file_questions.get()
            with verrou_natacha:
                if type_action == "QUESTION": traiter_question(donnee, client)
                elif type_action == "APPRENDRE":
                    contenu_pur = donnee.split(":", 1)[1].strip() if ":" in donnee else donnee.strip()
                    if not coll_exp.get(where_document={"$contains": contenu_pur})['ids']:
                        coll_exp.add(documents=[convertir_table_legacy(donnee)], ids=[f"exp_{int(time.time())}"])
                        print(f"📝 Appris : {contenu_pur[:50]}...")
                elif type_action == "RAZ":
                    coll_rel.delete(where={})
                    coll_exp.delete(where={})
                    historique_chat.clear()
                    sauvegarder_contexte(historique_chat)
                    print("Sweep : Mémoire et contexte réinitialisés.")
        except Exception as e: print(f"❌ Erreur Worker : {e}")
        finally: file_questions.task_done()


            
def handle_module_llm_request(client, module_id: str, payload_str: str):
    req_id = None
    t0 = time.monotonic()
    try:
        req = json.loads(payload_str)
        req_id = req.get("request_id")
        body = {
            "model": req.get("model", "local-model"),
            "messages": [
                {"role": "system", "content": (req.get("system_prompt", "") + (f"\n[Session active : interlocuteur = {nick_mod}]" if (nick_mod := (get_session_state().get("nickname") or "").strip()) and nick_mod.lower() not in ("joueur", "inconnu", "anonyme") else ""))},
                {"role": "user", "content": req.get("user_prompt", "")},
            ],
            "temperature": req.get("temperature", 0.3),
            "max_tokens": req.get("max_tokens", 90),
        }
        if req.get("json_mode"):
            body["response_format"] = {"type": "json_object"}

        with verrou_natacha:
            t_lock = time.monotonic()
            resp = requests.post(URL_SERVEUR, json=body, timeout=(10, 90))
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]

        print(
            f"✅ [MODULE {module_id}] OK en {time.monotonic() - t0:.1f}s "
            f"(attente lock: {t_lock - t0:.1f}s)",
            flush=True,
        )
        out = {"request_id": req_id, "ok": True, "content": content}
    except Exception as e:
        print(f"❌ [MODULE {module_id}] Erreur LLM ({time.monotonic() - t0:.1f}s) : {e}", flush=True)
        out = {"request_id": req_id, "ok": False, "error": str(e)}

    client.publish(f"natacha/modules/{module_id}/llm_response", json.dumps(out))




# --- BEGIN NATACHA SESSION STATE ---
import hashlib as _session_hashlib
import json as _session_json
import threading as _session_threading
import time as _session_time

_SESSION_LOCK = _session_threading.Lock()
SESSION_STATE = {
    "nickname": "Joueur",
    "voix_preset": "neutre",
    "contraste": "normal",
    "source": "",
}
_LAST_GREET_SIG = None
_LAST_GREET_TS = 0.0
_GREET_COOLDOWN_SEC = 15.0

def get_session_state():
    with _SESSION_LOCK:
        return dict(SESSION_STATE)

def handle_session_state(payload_bytes, client):
    global _LAST_GREET_SIG, _LAST_GREET_TS
    try:
        raw = payload_bytes.decode("utf-8", errors="replace") if isinstance(payload_bytes, (bytes, bytearray)) else str(payload_bytes)
        data = _session_json.loads(raw)
    except Exception as e:
        print(f"⚠️ [SESSION] JSON invalide : {e}", flush=True)
        return

    nickname = str(data.get("nickname") or "Joueur").strip() or "Joueur"
    voix_preset = str(data.get("voix_preset") or "neutre").strip()
    contraste = str(data.get("contraste") or "normal").strip()
    source = str(data.get("source") or "").strip()
    greet = bool(data.get("greet", False))

    with _SESSION_LOCK:
        SESSION_STATE.update({
            "nickname": nickname,
            "voix_preset": voix_preset,
            "contraste": contraste,
            "source": source,
        })

    nick_norm = nickname.lower()
    if not greet or nick_norm in ("", "joueur"):
        return

    now = _session_time.monotonic()
    sig = _session_hashlib.sha1(f"{nick_norm}|{source}".encode("utf-8")).hexdigest()[:10]
    with _SESSION_LOCK:
        if _LAST_GREET_SIG == sig and (now - _LAST_GREET_TS) < _GREET_COOLDOWN_SEC:
            return
        _LAST_GREET_SIG = sig
        _LAST_GREET_TS = now

    phrase = f"Salut {nickname}"
    print(f"👋 [SESSION] Accueil déclenché : {phrase}", flush=True)
    try:
        client.publish(TOPIC_REPONSE, phrase)
    except Exception as e:
        print(f"⚠️ [SESSION] Erreur publish {TOPIC_REPONSE} : {e}", flush=True)
# --- END NATACHA SESSION STATE ---

def on_message(client, userdata, msg):
    if msg.topic == "natacha/session/state":
        handle_session_state(msg.payload, client)
        return
    global oeil_statut, oeil_veste, oeil_emotion, en_traitement, buffer_oeil
    p = msg.payload.decode()

    if msg.topic.startswith("natacha/modules/") and msg.topic.endswith("/llm_request"):
        module_id = msg.topic.split("/")[2]
        threading.Thread(
            target=handle_module_llm_request,
            args=(client, module_id, p),
            daemon=True,
        ).start()
        return

    if msg.topic == "natacha/system/save_context":
        ok = sauvegarder_contexte(historique_chat)
        client.publish("natacha/system/context_saved", json.dumps({
            "status": "ok" if ok else "error",
            "messages": len(historique_chat)
        }))
        return

    if msg.topic == TOPIC_OEIL_DETECTION and OEIL_ACTIF:
        try:
            d = json.loads(p)
            if en_traitement:
                buffer_oeil = d
            else:
                oeil_statut, oeil_veste, oeil_emotion = d.get("statut"), d.get("couleur_vetement"), d.get("emotion")
        except:
            pass
        return

    action = None
    if msg.topic == TOPIC_QUESTION:
        action = ("QUESTION", p)
    elif msg.topic == TOPIC_APPRENDRE:
        action = ("APPRENDRE", p)
    elif msg.topic == TOPIC_RAZ and p == "CONFIRM_RAZ":
        action = ("RAZ", None)

    if action:
        try:
            file_questions.put(action, block=False)
        except queue.Full:
            print("\n⚠️ [DÉBORDEMENT] File MQTT saturée : message ignoré.")


# ==============================================================================
# 6. LANCEMENT
# ==============================================================================
status = verifier_sante_systeme()

KIWIX_OK = "OK" in status.get("Kiwix (Savoir)", "")

for service, etat in status.items(): 
    print(f"[{etat}] {service}")

if not KIWIX_OK:
    print("⚠️ Attention : Kiwix est détecté comme HORS LIGNE. Les recherches wiki ne fonctionneront pas.")

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        client.subscribe([
            (TOPIC_QUESTION, 0),
            (TOPIC_APPRENDRE, 0),
            (TOPIC_RAZ, 0),
            (TOPIC_OEIL_DETECTION, 0),
            ("natacha/system/save_context", 0),
            ("natacha/modules/+/llm_request",0),
            ("natacha/session/state", 0)
        ])
        print("📡 [MQTT] Connecté et abonné aux topics.", flush=True)
    else:
        print(f"❌ [MQTT] Échec connexion : {reason_code}", flush=True)

def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    print(f"⚠️ [MQTT] Déconnecté (code: {reason_code}). Reconnexion auto...", flush=True)

client = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2)
client.on_connect = on_connect
client.on_disconnect = on_disconnect
client.on_message = on_message

connecte = False
for tentative in range(1, 4):
    try:
        client.connect(BROKER, 1883)
        connecte = True
        break
    except Exception as e:
        print(f"❌ Tentative {tentative}/3 - Connexion Broker Impossible ({BROKER}) : {e}", flush=True)
        if tentative < 3:
            print("⏳ Nouvelle tentative dans 30 secondes...", flush=True)
            time.sleep(30)

if not connecte:
    print("❌ Abandon après 3 tentatives.", flush=True)
    exit(1)

threading.Thread(target=worker_natacha, daemon=True).start()
print(f"🚀 Natacha v33.15 en ligne. (DB: {CHROMA_DIR})")
client.loop_forever()
