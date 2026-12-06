import json
from pathlib import Path

LOCALES_DIR = Path(__file__).parent / "locales"
DEFAULT_LANG = "ru"
_cache: dict[str, dict] = {}


def load_locale(lang: str) -> dict:
    if lang not in _cache:
        path = LOCALES_DIR / f"{lang}.json"
        if not path.exists():
            path = LOCALES_DIR / f"{DEFAULT_LANG}.json"
        with open(path, encoding="utf-8") as f:
            _cache[lang] = json.load(f)
    return _cache[lang]


def get_text(lang: str, key: str, **kwargs) -> str:
    """Достаёт перевод по ключу вида 'menu.main' с подстановкой."""
    data = load_locale(lang)
    try:
        for part in key.split("."):
            data = data[part]
    except (KeyError, TypeError):
        return key  # fallback: видно в логах, что ключа нет
    return data.format(**kwargs) if kwargs else data
