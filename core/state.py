from core.languages import Language


class AppState:
    """Holds the current language. Persistence goes through ft.SharedPreferences (async)."""

    def __init__(self, prefs, saved_lang: str = "ar"):
        self.prefs = prefs
        self.loc = Language(saved_lang or "ar")

    async def set_lang(self, lang: str):
        self.loc.set_lang(lang)
        try:
            await self.prefs.set("lang", self.loc.lang)
        except Exception:
            pass

    async def toggle_lang(self):
        self.loc.toggle()
        try:
            await self.prefs.set("lang", self.loc.lang)
        except Exception:
            pass
