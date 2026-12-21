import json
import time
import requests

URL = "http://127.0.0.1:8000/v1/chat/completions"

# Prompt minimal pour tester la vitesse brute sans historique

payload = {
    "model": "Mistral-Nemo-Instruct-2407-Q4_K_M.gguf",
    "messages": [
        {
            "role": "user",
            "content": "Pourquoi le ciel est bleu ? Réponds en une seule phrase courte.",
        }
    ],
    "stream": True,
    "temperature": 0.7,
    "max_tokens": 50,
}


print("🚀 Envoi de la requête au serveur LLM...")
start_time = time.time()
first_token_time = None

try:
    response = requests.post(URL, json=payload, stream=True)

    print("--- Réponse du modèle ---")
    for line in response.iter_lines():
        if line:
            # Décoder la ligne du flux SSE (Server-Sent Events)
            line_text = line.decode("utf-8")
            if line_text.startswith("data: "):
                data_str = line_text[6:]
                if data_str.strip() == "[DONE]":
                    break

                try:
                    data = json.loads(data_str)
                    token = data["choices"][0]["delta"].get("content", "")

                    if token:
                        if first_token_time is None:
                            first_token_time = time.time()
                            print(
                                f"\n⏱️ Temps pour le PREMIER TOKEN : {first_token_time - start_time:.2f} secondes\n"
                            )

                        print(token, end="", flush=True)
                except json.JSONDecodeError:
                    pass

    end_time = time.time()
    print("\n-------------------------")
    print(f"⏱️ Temps TOTAL de génération : {end_time - start_time:.2f} secondes")

except Exception as e:
    print(f"\n❌ Erreur de connexion : {e}")
