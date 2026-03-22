"""
Base scraper contract.

Every game scraper must subclass BaseScraper and implement:
  - list_sets()    → list[SetInfo]
  - scrape_set()   → Iterator[CardData]
  - scrape_prices() → Iterator[PriceData]   (yield nothing if no price source)

CardData and SetInfo are plain dicts with documented keys — using TypedDict
subclasses here purely for self-documentation; no runtime enforcement.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator, TypedDict


class SetInfo(TypedDict, total=False):
    game: str
    set_code: str
    set_name: str
    language: str
    card_count: int | None
    release_date: str | None
    series: str | None


class CardData(TypedDict, total=False):
    # Identity
    game: str
    set_code: str
    set_name: str
    number: str
    variant: str           # "normal" | "holofoil" | "reverse_holofoil" | …
    language: str

    # Required
    name: str
    rarity: str
    image_url: str

    # Preferred
    illustrator: str
    card_type: str
    subtype: str
    hp: str
    evolves_from: str
    series: str
    release_date: str
    set_total: int

    # Pricing
    price_usd: float | None
    price_usd_low: float | None
    price_usd_high: float | None


class PriceData(TypedDict, total=False):
    game: str
    set_code: str
    number: str
    variant: str
    language: str
    price_usd: float | None
    price_usd_low: float | None
    price_usd_high: float | None


class BaseScraper(ABC):
    """Abstract base class that every game scraper must implement."""

    GAME: str      # e.g. "pokemon_en"
    LANGUAGE: str  # e.g. "en"

    @abstractmethod
    def list_sets(self) -> list[SetInfo]:
        """Return metadata for every available set in this game/language."""

    @abstractmethod
    def scrape_set(self, set_code: str) -> Iterator[CardData]:
        """
        Yield one CardData dict per card variant in the given set.
        A single card number may produce multiple rows (one per variant).
        """

    def scrape_prices(self, set_code: str) -> Iterator[PriceData]:
        """
        Yield price-only dicts for cards in the given set.
        Default: yield nothing (override in scrapers that have a price source).
        """
        return iter([])
