import os


class Config:
    # ── Flask ──────────────────────────────────────────────────────────────
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")
    WTF_CSRF_ENABLED = True

    # ── Database ───────────────────────────────────────────────────────────
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:////app/instance/tcg.db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # ── Output ─────────────────────────────────────────────────────────────
    OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "/app/output")

    # ── Pokemon EN (pokemontcg.io) ─────────────────────────────────────────
    POKEMON_TCG_API_KEY = os.environ.get("POKEMON_TCG_API_KEY", "")
    POKEMON_TCG_API_BASE = "https://api.pokemontcg.io/v2"

    # ── Pokemon JP (pokemon-card.com) ──────────────────────────────────────
    POKEMON_JP_BASE_URL = "https://www.pokemon-card.com"
    POKEMON_JP_USER_AGENT = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )

    # ── Schedules (cron, UTC) ──────────────────────────────────────────────
    # Weekly full scrape: Sunday 02:00 UTC
    WEEKLY_SCRAPE_DAY = "sun"
    WEEKLY_SCRAPE_HOUR = 2

    # Daily price update: 03:00 UTC
    DAILY_PRICE_HOUR = 3

    # ── Scraping behaviour ─────────────────────────────────────────────────
    REQUEST_TIMEOUT = 30        # seconds per HTTP request
    REQUEST_DELAY = 0.5         # seconds between requests (polite scraping)
    MAX_RETRIES = 3
