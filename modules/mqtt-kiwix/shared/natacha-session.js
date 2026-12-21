(function (global) {
  const STORAGE_KEY = "natacha_session_v1";

  const DEFAULTS = {
    session_hash: null,
    nickname: "Joueur",
    interets: [],
    voix_preset: "neutre",
    contraste: "normal",
    source: "client_local"
  };

  function generateHash() {
    const bytes = new Uint8Array(8);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function sanitize(raw) {
    const data = Object.assign({}, DEFAULTS, raw || {});
    data.nickname = String(data.nickname || "Joueur").trim().slice(0, 24) || "Joueur";
    data.interets = Array.isArray(data.interets) ? data.interets.map(String) : [];
    data.voix_preset = ["neutre", "tsf_1950", "robot_sympa", "veille_calme"].includes(data.voix_preset)
      ? data.voix_preset
      : "neutre";
    data.contraste = data.contraste === "fort" ? "fort" : "normal";
    if (!data.session_hash) {
      data.session_hash = generateHash();
    }
    return data;
  }

  function getSession() {
    try {
      const saved = sessionStorage.getItem(STORAGE_KEY);
      if (saved) return sanitize(JSON.parse(saved));
    } catch (_) {}
    return sanitize({});
  }

  function saveSession(partial) {
    const next = sanitize(Object.assign({}, getSession(), partial || {}));
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch (_) {}
    applySessionUI(next);
    return next;
  }

  function clearSession() {
    try {
      sessionStorage.removeItem(STORAGE_KEY);
    } catch (_) {}
    const fresh = sanitize({});
    applySessionUI(fresh);
    return fresh;
  }

  function applySessionUI(session) {
    const s = session || getSession();

    // Contraste via attribut sur <html>
    document.documentElement.setAttribute("data-contraste", s.contraste);

    // Mise à jour automatique des éléments marqués data-nickname
    document.querySelectorAll("[data-nickname]").forEach((el) => {
      el.textContent = s.nickname;
    });

    // Mise à jour du <title> s'il contient data-title-template
    const titleTpl = document.documentElement.getAttribute("data-title-template");
    if (titleTpl) {
      document.title = titleTpl.replace("{nickname}", s.nickname);
    }
  }

  function onSessionChange(callback) {
    window.addEventListener("storage", (e) => {
      if (e.key === STORAGE_KEY) {
        const s = getSession();
        applySessionUI(s);
        if (typeof callback === "function") callback(s);
      }
    });
  }

  global.NatachaSession = {
    getSession,
    saveSession,
    clearSession,
    applySessionUI,
    onSessionChange
  };

  document.addEventListener("DOMContentLoaded", () => applySessionUI());
})(window);

