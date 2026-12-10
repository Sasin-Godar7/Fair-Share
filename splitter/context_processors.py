"""Template context processors for language selection."""

from .i18n import get_translations


def ui_language(request):
    """Inject active UI language code ('en' or 'ne') and translation dictionary `t`."""
    raw_lang = request.session.get("ui_lang", "en")
    lang_code, strings = get_translations(raw_lang)
    return {
        "ui_lang": lang_code,
        "t": strings,
    }
