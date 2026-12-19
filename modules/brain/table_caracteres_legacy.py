import html
import re

TABLE_CARACTERES_LEGACY = {
    # Apostrophes, guillemets & tirets
    "&#039;": "'",
    "&#39;": "'",
    "&#x27;": "'",
    "&apos;": "'",
    "&rsquo;": "’",
    "&lsquo;": "‘",
    "&#8217;": "’",
    "&#8216;": "‘",
    "&rdquo;": "”",
    "&ldquo;": "“",
    "&#8220;": "“",
    "&#8221;": "”",
    "&laquo;": "«",
    "&raquo;": "»",
    "&ndash;": "–",
    "&mdash;": "—",
    "&#8211;": "–",
    "&#8212;": "—",
    "&hellip;": "…",
    "&#8230;": "…",
    "&quot;": '"',
    "&#34;": '"',
    "&amp;": "&",
    "&#38;": "&",
    "&lt;": "<",
    "&gt;": ">",
    "&nbsp;": " ",
    "&#160;": " ",
    "&shy;": "",
    # Accents français courants
    "&agrave;": "à", "&Agrave;": "À",
    "&aacute;": "á", "&Aacute;": "Á",
    "&acirc;": "â", "&Acirc;": "Â",
    "&auml;": "ä", "&Auml;": "Ä",
    "&aelig;": "æ", "&AElig;": "Æ",
    "&ccedil;": "ç", "&Ccedil;": "Ç",
    "&egrave;": "è", "&Egrave;": "È",
    "&eacute;": "é", "&Eacute;": "É",
    "&ecirc;": "ê", "&Ecirc;": "Ê",
    "&euml;": "ë", "&Euml;": "Ë",
    "&igrave;": "ì", "&Igrave;": "Ì",
    "&iacute;": "í", "&Iacute;": "Í",
    "&icirc;": "î", "&Icirc;": "Î",
    "&iuml;": "ï", "&Iuml;": "Ï",
    "&ograve;": "ò", "&Ograve;": "Ò",
    "&oacute;": "ó", "&Oacute;": "Ó",
    "&ocirc;": "ô", "&Ocirc;": "Ô",
    "&ouml;": "ö", "&Ouml;": "Ö",
    "&oelig;": "œ", "&OElig;": "Œ",
    "&ugrave;": "ù", "&Ugrave;": "Ù",
    "&uacute;": "ú", "&Uacute;": "Ú",
    "&ucirc;": "û", "&Ucirc;": "Û",
    "&uuml;": "ü", "&Uuml;": "Ü",
    "&yuml;": "ÿ", "&Yuml;": "Ÿ",
}

_LEGACY_KEYS = sorted(TABLE_CARACTERES_LEGACY.keys(), key=len, reverse=True)
_LEGACY_RE = re.compile("|".join(re.escape(k) for k in _LEGACY_KEYS))

_RSS_TAIL_RE = re.compile(
    r"(?:\s*(?:L’article|L'article)\b.*?\best apparu en premier sur\b[^.]*\.?"
    r"|\s*The post\b.*?\bappeared first on\b[^.]*\.?\s*)$",
    re.IGNORECASE,
)

def convertir_table_legacy(texte: str, strip_rss: bool = True) -> str:
    if not texte:
        return ""
    s = texte
    for _ in range(2):
        s_next = _LEGACY_RE.sub(lambda m: TABLE_CARACTERES_LEGACY[m.group(0)], s)
        s_next = html.unescape(s_next)
        if s_next == s:
            break
        s = s_next

    s = s.replace("\u00a0", " ")
    if strip_rss:
        s = _RSS_TAIL_RE.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s).strip()
    return s
