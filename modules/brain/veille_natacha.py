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
# PROJET NATACHA - MODULE RECHERCHE ACTUALITES SUR FLUX RSS/INTERNET
# ==============================================================================


import feedparser
import paho.mqtt.client as mqtt
import time
import requests
import re
from pathlib import Path

# Configuration
BROKER = "192.168.1.80"
TOPIC_APPRENDRE = "natacha/apprendre"
FEEDS = [
    "https://cnes.fr/fr/rss.xml", "https://www.esa.int/rssfeed/France",
    "https://www.france24.com/fr/rss", "https://www.lemonde.fr/international/rss_full.xml",
    "https://www.courrierinternational.com/feed/all/rss.xml", "https://next.ink/feed/",
    "https://www.radioamateur.org/rss/news.xml", "https://lenergeek.com/feed/",
    "https://www.techniques-ingenieur.fr/actualite/feed/",
    "https://www.science-et-vie.com/feed" # La petite touche de curiosité en plus
]

def internet_disponible():
    try:
        requests.get("https://www.google.com", timeout=5)
        return True
    except:
        return False

import html as _html
import sys as _sys
for _cand in (
    Path(__file__).resolve().parent,
    Path.home() / "Natacha-Project/modules/brain",
):
    if _cand.exists() and str(_cand) not in _sys.path:
        _sys.path.insert(0, str(_cand))
try:
    from table_caracteres_legacy import convertir_table_legacy as _convertir_legacy
except Exception:
    def _convertir_legacy(texte: str, strip_rss: bool = True) -> str:
        s = _html.unescape(texte or "")
        return " ".join(s.replace("\u00a0", " ").split())

def clean_html(raw_html):
    if not raw_html:
        return ""
    cleantext = re.sub(r"<[^>]+>", " ", str(raw_html))
    return _convertir_legacy(cleantext, strip_rss=True)

def scan_news():
    client = mqtt.Client()
    try:
        client.connect(BROKER, 1883, 60)
        print("🔭 Connexion au Broker MQTT réussie.")
        
        for url in FEEDS:
            feed = feedparser.parse(url)
            # On prend les 2 plus fraîches pour ne pas saturer ChromaDB
            for entry in feed.entries[:2]: 
                description = clean_html(entry.get('description', ''))
                title_clean = _convertir_legacy(entry.get("title", ""), strip_rss=False)
                info = _convertir_legacy(f"ACTU {time.strftime('%Y-%m-%d')} : {title_clean}. {description}")
                
                print(f"📡 Envoi à Natacha : {entry.title[:50]}...")
                client.publish(TOPIC_APPRENDRE, info)
                time.sleep(1) 
        
        client.disconnect()
    except Exception as e:
        print(f"❌ Erreur MQTT ou Scan : {e}")

if __name__ == "__main__":
    print("🚀 Module de veille activé.")
    while True:
        if internet_disponible():
            print("🌐 Internet OK. Mise à jour des connaissances...")
            scan_news()
            # On attend 6 heures avant le prochain scan (21600 secondes)
            time.sleep(21600)
        else:
            print("☁️ Pas d'internet. Nouvelle tentative dans 5 minutes...")
            time.sleep(300)
