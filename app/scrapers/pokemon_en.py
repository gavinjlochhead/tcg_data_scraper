"""
Pokemon TCG English scraper using the pokemontcg.io v2 API.

Key behaviour:
- Each API card is expanded into one row per TCGPlayer price variant,
  so a card may produce rows for "normal", "holofoil", "reverse_holofoil", etc.
- If a card has no TCGPlayer pricing at all it still produces a single "normal" row.
- Prices are retrieved on every scrape, and also via scrape_prices() for the
  lightweight daily price-only update path.
- An optional POKEMON_TCG_API_KEY in config raises the rate-limit ceiling from
  1 000 to 20 000 requests/day.
"""
from __future__ import annotations

import logging
import time
from typing import Iterator

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.config import Config
from app.scrapers import BaseScraper, CardData, PriceData, SetInfo

log = logging.getLogger(__name__)

# Mapping from pokemontcg.io TCGPlayer price key → our canonical variant name
VARIANT_MAP: dict[str, str] = {
    "normal": "normal",
    "holofoil": "holofoil",
    "reverseHolofoil": "reverse_holofoil",
    "1stEditionHolofoil": "1st_edition_holofoil",
    "1stEditionNormal": "1st_edition_normal",
    "unlimitedHolofoil": "unlimited_holofoil",
    "unlimitedNormal": "unlimited_normal",
}

PAGE_SIZE = 250


def _make_session(api_key: str = "") -> requests.Session:
    session = requests.Session()
    if api_key:
        session.headers["X-Api-Key"] = api_key
    retry = Retry(
        total=Config.MAX_RETRIES,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


class PokemonENScraper(BaseScraper):
    GAME = "pokemon_en"
    LANGUAGE = "en"

    def __init__(self):
        self.session = _make_session(Config.POKEMON_TCG_API_KEY)
        self.base = Config.POKEMON_TCG_API_BASE

    # ── Internal helpers ────────────────────────────────────────────────────

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base}{path}"
        resp = self.session.get(url, params=params, timeout=Config.REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    # ── Public API ──────────────────────────────────────────────────────────

    def list_sets(self) -> list[SetInfo]:
        data = self._get("/sets", params={"orderBy": "releaseDate"})
        sets = []
        for s in data.get("data", []):
            sets.append(SetInfo(
                game=self.GAME,
                set_code=s["id"],
                set_name=s["name"],
                language=self.LANGUAGE,
                card_count=s.get("total"),
                release_date=s.get("releaseDate"),
                series=s.get("series"),
            ))
        log.info("Pokemon EN: found %d sets", len(sets))
        return sets

    def scrape_set(self, set_code: str) -> Iterator[CardData]:
        """
        Yield one CardData per variant for every card in the set.
        """
        page = 1
        total_yielded = 0
        while True:
            data = self._get("/cards", params={
                "q": f"set.id:{set_code}",
                "page": page,
                "pageSize": PAGE_SIZE,
                "orderBy": "number",
            })
            cards = data.get("data", [])
            if not cards:
                break
            for api_card in cards:
                yield from self._expand_card(api_card)
                total_yielded += 1
            if len(cards) < PAGE_SIZE:
                break
            page += 1
            time.sleep(Config.REQUEST_DELAY)

        log.debug("Pokemon EN set %s: yielded %d card records", set_code, total_yielded)

    def scrape_prices(self, set_code: str) -> Iterator[PriceData]:
        """
        Lightweight price-only update.  Hits the same endpoint but only
        yields the price-relevant fields to avoid touching card metadata.
        """
        page = 1
        while True:
            data = self._get("/cards", params={
                "q": f"set.id:{set_code}",
                "page": page,
                "pageSize": PAGE_SIZE,
                "select": "id,number,set,tcgplayer",
            })
            cards = data.get("data", [])
            if not cards:
                break
            for api_card in cards:
                yield from self._extract_prices(api_card)
            if len(cards) < PAGE_SIZE:
                break
            page += 1
            time.sleep(Config.REQUEST_DELAY)

    # ── Private helpers ─────────────────────────────────────────────────────

    def _expand_card(self, card: dict) -> Iterator[CardData]:
        """
        Expand one API card object into one CardData per variant.
        Falls back to a single "normal" row if no TCGPlayer price data.
        """
        set_obj = card.get("set", {})

        base: CardData = {
            "game": self.GAME,
            "set_code": set_obj.get("id", ""),
            "set_name": set_obj.get("name", ""),
            "number": card.get("number", ""),
            "language": self.LANGUAGE,
            "name": card.get("name", ""),
            "rarity": card.get("rarity", ""),
            "image_url": card.get("images", {}).get("large", ""),
            "illustrator": card.get("artist", ""),
            "card_type": (card.get("supertype") or ""),
            "subtype": ", ".join(card.get("subtypes") or []),
            "hp": card.get("hp", ""),
            "evolves_from": card.get("evolvesFrom", ""),
            "series": set_obj.get("series", ""),
            "release_date": set_obj.get("releaseDate", ""),
            "set_total": set_obj.get("total"),
        }

        prices_dict: dict = (
            card.get("tcgplayer", {}).get("prices", {})
        )

        if not prices_dict:
            yield {**base, "variant": "normal", "price_usd": None,
                   "price_usd_low": None, "price_usd_high": None}
            return

        for api_variant, price_data in prices_dict.items():
            variant_name = VARIANT_MAP.get(api_variant, api_variant)
            yield {
                **base,
                "variant": variant_name,
                "price_usd": price_data.get("market") or price_data.get("mid"),
                "price_usd_low": price_data.get("low"),
                "price_usd_high": price_data.get("high"),
            }

    def _extract_prices(self, card: dict) -> Iterator[PriceData]:
        set_id = card.get("set", {}).get("id", "")
        number = card.get("number", "")
        prices_dict: dict = (
            card.get("tcgplayer", {}).get("prices", {})
        )
        if not prices_dict:
            return
        for api_variant, price_data in prices_dict.items():
            variant_name = VARIANT_MAP.get(api_variant, api_variant)
            yield PriceData(
                game=self.GAME,
                set_code=set_id,
                number=number,
                variant=variant_name,
                language=self.LANGUAGE,
                price_usd=price_data.get("market") or price_data.get("mid"),
                price_usd_low=price_data.get("low"),
                price_usd_high=price_data.get("high"),
            )
