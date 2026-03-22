"""
Scraper registry.

To add a new game:
  1. Create app/scrapers/<game>.py subclassing BaseScraper
  2. Add an entry here: "game_key": MyGameScraper
  3. Add scheduler jobs in app/services/schedule_service.py

Nothing else needs to change.
"""
from __future__ import annotations

from app.scrapers import BaseScraper


def _get_registry() -> dict[str, type[BaseScraper]]:
    # Imported lazily here to avoid circular imports at module load time
    from app.scrapers.pokemon_en import PokemonENScraper
    from app.scrapers.pokemon_jp import PokemonJPScraper

    return {
        "pokemon_en": PokemonENScraper,
        "pokemon_jp": PokemonJPScraper,
    }


def get_scraper(game: str) -> BaseScraper:
    registry = _get_registry()
    cls = registry.get(game)
    if cls is None:
        raise ValueError(f"No scraper registered for game: {game!r}. "
                         f"Available: {list(registry)}")
    return cls()


def list_games() -> list[str]:
    return list(_get_registry().keys())
