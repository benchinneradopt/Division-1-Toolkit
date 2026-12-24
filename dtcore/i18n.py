"""
Languages for the desktop app's own text: English, Ukrainian, Russian.

T("English text") returns the text in the chosen language (Settings > Language, or the first step
of the setup guide). Unknown text comes back in English. The language is read once per start; the
app restarts to switch. Tool pages are English for now.
"""
from . import settings
from .i18n_data import UK, RU

LANGS = [("en", "English"), ("uk", "Українська"), ("ru", "Русский")]
_TABLES = {"uk": UK, "ru": RU}
_LANG = []


def lang():
    if not _LANG:
        code = settings.load().get("lang") or "en"
        _LANG.append(code if code in dict(LANGS) else "en")
    return _LANG[0]


def T(text):
    table = _TABLES.get(lang())
    return table.get(text, text) if table else text
