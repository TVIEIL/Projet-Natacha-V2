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
# VERSION : 33.14 (Persistance Contexte & Orchestration Extinction)
# AUTEUR : Thierry VIEIL
# DATE : 06 Décembre 2026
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
                print(f"  [CTX] Contexte restauré ({len(data)} messages).")
                return deque(data, maxlen=20)
        except Exception as e:
            print(f"  [CTX] Erreur lecture contexte : {e}")
    return deque(maxlen=20)

def sauvegarder_contexte(historique):
    try:
        with open(CONTEXT_FILE, "w", encoding="utf-8") as f:
            json.dump(list(historique), f, ensure_ascii=False, indent=2)
        print(f"  [CTX] Contexte sauvegardé ({len(historique)} messages).")
        return True
    except Exception as e:
        print(f"  [CTX] Erreur sauvegarde contexte : {e}")
        return False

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
        texte_final = re.sub(r'\s+', ' ', texte).strip()
        
        return f"DONNÉES WIKI SUR {recherche.upper()} :\n{texte_final[:2000]}"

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

    q_low = question.lower()

    # --- BYPASS DES PHRASES DE COURTOISIE ---
    if "?" not in q_low and len(q_low.split()) <= 4 and any(mot in q_low for mot in ["merci", "revoir", "bonne nuit"]):
        reponses_merci = [
            "De rien ! C'est toujours un plaisir de t'aider.",
            "Avec plaisir ! Dis-moi si tu as besoin d'autre chose.",
            "Pas de quoi, mon ami ! Je reste à l'écoute.",
            "À ton service ! C'est ça, la complicité."
        ]
        reponse_directe = random.choice(reponses_merci)
        print("\nNa: ", end="", flush=True)
        client_mqtt.publish(TOPIC_REPONSE, reponse_directe)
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
    prenom_maitre_str = str(PRENOM_MAITRE).lower() if PRENOM_MAITRE else "thierry"
    est_le_maitre = is_authenticated or (prenom_maitre_str in q_low)

    mots_save = ["enregistre", "mémorise", "souviens"]
    mots_news = ["nouvelles", "neuf", "actu", "actualité", "infos", "news", "journal", "flash"]
    mots_cles_wiki = ["physique", "tension", "kiwix", "wiki", "recherche", "qx", "fermi", "loi", "ohm", "ampere"]
    mots_cles_perso = ["mon", "ma", "mes", "moi", "père", "maman", "frère", "famille", "indicatif", "métier", "boulot", "travail", "né", "née", "naissance", "anniversaire"]

    est_salutation = any(mot in q_low for mot in ["bonjour", "salut", "ça va", "allo", "wesh"])
    veut_memoriser = any(m in q_low for m in mots_save)
    veut_chercher_news = (any(m in q_low for m in mots_news) or ("aujourd'hui" in q_low)) and not est_salutation
    veut_wiki = any(mot in q_low for mot in mots_cles_wiki) and not est_salutation
    est_question_perso = any(mot in q_low for mot in mots_cles_perso) or (prenom_maitre_str in q_low)

    # --- 3. EXÉCUTION DES TÂCHES PARALLÈLES ---
    with ThreadPoolExecutor(max_workers=2) as executor:
        futur_souvenirs = executor.submit(emb_fn, [question]) if (est_question_perso or veut_chercher_news) else None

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
    if q_vec is not None and est_question_perso:
        try:
            res_rel = coll_rel.query(query_embeddings=[q_vec], n_results=5)
            if res_rel['documents'] and res_rel['documents'][0]:
                souvenirs_perso = "\n".join([str(d) for d in res_rel['documents'][0] if d])

            mots_famille = ["frère", "frere", "mère", "mere", "père", "pere", "maman", "papa", "famille", "parents", "né", "née", "naissance", "anniversaire"]
            annees_question = re.findall(r'\b(19[0-9]{2}|20[0-9]{2})\b', q_low)
            if any(f in q_low for f in mots_famille) or prenom_maitre_str in q_low or annees_question:
                toutes_les_news_rel = coll_rel.get()
                mots_cibles = mots_famille + ["laurent", "claudine", "aimé", prenom_maitre_str, INDICATIF_MAITRE.lower()] + annees_question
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
    consigne_longueur = "Développe largement ta réponse en citant les détails des données de référence." if veut_detail else "Sois concise et naturelle."

    if est_le_maitre:
        role_instruction = (
            f"STATUT : MAÎTRE RECONNU. Tu parles à ton créateur {PRENOM_MAITRE} {NOM_MAITRE} ({INDICATIF_MAITRE}). Ne salue l'utilisateur qu'au tout premier message de la session, jamais dans les réponses suivantes"
            "Tu as l'interdiction absolue de le vouvoyer. Tutoie-le, sois très complice, amicale et directe."
        )
    else:
        role_instruction = "Tu parles à un utilisateur. Tutoie-le obligatoirement. Sois décontractée."

    bloc_contexte = ""
    if contexte_actualites:
        bloc_contexte += f"### ACTUALITÉS DU JOUR :\n{contexte_actualites}\n--------------------------\n"
        intro = obtenir_intro_naturelle()

    if savoir_physique:
        bloc_contexte += f"### DONNÉES DE RÉFÉRENCE (KIWIX) :\n{savoir_physique}\n--------------------------\n"
        intro = obtenir_intro_naturelle()
    elif veut_wiki:
        bloc_contexte += "NOTE KIWIX : Aucun article correspondant n'a été trouvé dans l'encyclopédie locale. Dis simplement que tu n'as pas trouvé cette page dans Kiwix, sans inventer.\n"

    if souvenirs_perso and est_question_perso and not contexte_actualites:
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

    if contexte_actualites:
        prompt += "Résume directement et naturellement les actualités du jour fournies ci-dessus en présentant chaque fait marquant, sans demander à l'utilisateur de choisir un sujet, sans préfixe ni signature.\n"
    elif savoir_physique:
        prefixe_intro = f"Commence directement ta réponse par : {intro} " if intro else ""
        prompt += f"{prefixe_intro}Synthétise et développe clairement les données de référence Kiwix fournies ci-dessus pour répondre à la question, sans préfixe ni signature.\n"
    elif intro:
        prompt += f"Commence directement ta réponse par : {intro}\n"
    else:
        prompt += "Réponds directement à la question de manière brève, chaleureuse et amicale, sans préfixe ni signature.\n"

    try:
        print("\r\n\r\nPrompt :\r\n" + prompt + "\r\n")
        print("  [Step 4] Envoi au LLM...")

        # Purge préventive de l'historique si on approche des 75% de n_ctx (8192 tokens ~ 22000 chars)
        MAX_CHARS_CTX = 20000
        while len(historique_chat) >= 2 and (len(prompt) + len(question) + sum(len(m["content"]) for m in historique_chat)) > MAX_CHARS_CTX:
            historique_chat.popleft()
            historique_chat.popleft()
            print("  [CTX] Ancien échange purgé pour préserver la fenêtre de contexte.")

        print("\nNa: ", end="", flush=True)
        reponse_full, phrase_buf = "", ""
        stream_id = uuid.uuid4().hex[:12]
        dans_bloc_code = False
        code_annonce = False

        # Jusqu'à 3 passes automatiques si finish_reason == "length"
        for passe in range(3):
            messages_llm = [{"role": "system", "content": prompt}]
            messages_llm.extend(list(historique_chat))
            messages_llm.append({"role": "user", "content": question})
            if reponse_full:
                messages_llm.append({"role": "assistant", "content": reponse_full})

            payload = {
                "messages": messages_llm,
                "stream": True,
                "max_tokens": 2048,
                "temperature": 0.3,
                "stop": [
                    "</s>",
                    "[INST]",
                    "[/INST]",
                    "Interlocuteur:",
                    "SYSTEME:",
                    "###FIN###"
                ]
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
                                            client_mqtt.publish(TOPIC_REPONSE, texte_vocal)
                                        if not code_annonce:
                                            client_mqtt.publish(TOPIC_REPONSE, "Je t'affiche le code directement sur ton tableau de bord.")
                                            code_annonce = True
                                        dans_bloc_code = True
                                    else:
                                        dans_bloc_code = False
                                    phrase_buf = apres

                                if not dans_bloc_code and any(p in token for p in [".", "!", "?", "\n"]):
                                    if "`" not in phrase_buf:
                                        phrase_propre = phrase_buf.replace("#", "").strip()
                                        if phrase_propre:
                                            client_mqtt.publish(TOPIC_REPONSE, phrase_propre)
                                        phrase_buf = ""
                        except Exception:
                            continue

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
            client_mqtt.publish(TOPIC_REPONSE, reliquat)

        client_mqtt.publish("natacha/dashboard/stream", json.dumps({
            "id": stream_id,
            "chunk": "",
            "done": True
        }))

        print("\n\n  [Step 5] Réponse terminée.\n")
        
        # Mémoriser cet échange dans l'historique glissant et le persister sur disque
        if reponse_full.strip():
            historique_chat.append({"role": "user", "content": question})
            historique_chat.append({"role": "assistant", "content": reponse_full.strip()})
            sauvegarder_contexte(historique_chat)
            
        # Sauvegarde en mémoire si demandé
        if veut_memoriser:
            info = question
            for t in mots_save:
                info = re.compile(re.escape(t), re.IGNORECASE).sub("", info).strip()
            if len(info) > 3:
                coll_rel.add(documents=[info], ids=[f"rel_{int(time.time())}"])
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
                        coll_exp.add(documents=[donnee], ids=[f"exp_{int(time.time())}"])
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
                {"role": "system", "content": req.get("system_prompt", "")},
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




def on_message(client, userdata, msg):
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
            ("natacha/modules/+/llm_request",0)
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
print(f"🚀 Natacha v33.14 en ligne. (DB: {CHROMA_DIR})")
client.loop_forever()
