import importlib
import json
from pathlib import Path

def load_modules(app, modules_dir="modules"):
    """Scanne le dossier modules/ et enregistre chaque module actif dans Flask."""
    loaded_modules = []
    base_path = Path(modules_dir)

    if not base_path.exists():
        base_path.mkdir(parents=True, exist_ok=True)
        return loaded_modules

    for item in sorted(base_path.iterdir()):
        manifest_file = item / "manifest.json"
        if not item.is_dir() or not manifest_file.exists():
            continue

        with open(manifest_file, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        if not manifest.get("enabled", True):
            continue

        module_id = manifest["id"]
        try:
            # Importe modules.<module_id>.routes
            mod = importlib.import_module(f"{modules_dir}.{module_id}.routes")
            bp = getattr(mod, "bp", None)
            if bp:
                app.register_blueprint(bp, url_prefix=f"/modules/{module_id}")
                loaded_modules.append(manifest)
                print(f"[Dashboard] Module chargé : {manifest['name']} (/modules/{module_id})")
        except Exception as e:
            print(f"[Dashboard] Erreur chargement module '{module_id}' : {e}")

    # Rend la liste des modules disponible dans tous les templates HTML
    @app.context_processor
    def inject_modules():
        return {"dashboard_modules": loaded_modules}

    return loaded_modules

