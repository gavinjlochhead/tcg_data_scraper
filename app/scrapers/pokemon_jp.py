"""
Pokemon TCG Japanese scraper targeting pokemon-card.com.

The official Japanese Pokemon Card site (pokemon-card.com) exposes an
expansion list and card search via HTML pages.  This scraper:
  1. Fetches the expansion dropdown to build list_sets()
  2. Paginates through card search results per expansion for scrape_set()
  3. No price source exists for Japanese cards; scrape_prices() yields nothing.

Note: The site layout may change.  If requests start returning unexpected
HTML the scraper will log a warning and return empty results rather than crash.
"""
from __future__ import annotations

import logging
import time
from typing import Iterator

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.config import Config
from app.scrapers import BaseScraper, CardData, PriceData, SetInfo

log = logging.getLogger(__name__)

JP_BASE = "https://www.pokemon-card.com"
JP_CARD_SEARCH = f"{JP_BASE}/card-search/"


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": Config.POKEMON_JP_USER_AGENT,
        "Accept-Language": "ja,en;q=0.9",
        "Referer": JP_BASE,
    })
    retry = Retry(
        total=Config.MAX_RETRIES,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


class PokemonJPScraper(BaseScraper):
    GAME = "pokemon_jp"
    LANGUAGE = "jp"

    def __init__(self):
        self.session = _make_session()

    # ── Public API ──────────────────────────────────────────────────────────

    def list_sets(self) -> list[SetInfo]:
        """
        Parse the expansion dropdown from the card search page to get
        all available Japanese sets.
        """
        try:
            resp = self.session.get(JP_CARD_SEARCH, timeout=Config.REQUEST_TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.error("Pokemon JP: failed to fetch expansion list: %s", exc)
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        sets: list[SetInfo] = []

        # The expansion select has name="expansion_code" on the search form
        select = soup.find("select", {"name": "expansion_code"})
        if not select:
            log.warning("Pokemon JP: expansion dropdown not found — site layout may have changed")
            return []

        for option in select.find_all("option"):
            code = option.get("value", "").strip()
            name = option.get_text(strip=True)
            if not code or code == "0":
                continue
            sets.append(SetInfo(
                game=self.GAME,
                set_code=code,
                set_name=name,
                language=self.LANGUAGE,
                card_count=None,
                release_date=None,
                series=None,
            ))

        log.info("Pokemon JP: found %d sets", len(sets))
        return sets

    def scrape_set(self, set_code: str) -> Iterator[CardData]:
        """
        Paginate through search results for a given expansion code.
        Each result page is parsed for card thumbnails and detail links.
        """
        page = 1
        found_any = False

        while True:
            cards = list(self._fetch_page(set_code, page))
            if not cards:
                if not found_any:
                    log.warning("Pokemon JP: no cards found for set %s", set_code)
                break
            found_any = True
            yield from cards

            # If fewer than 20 results the page was the last
            if len(cards) < 20:
                break
            page += 1
            time.sleep(Config.REQUEST_DELAY)

    def scrape_prices(self, set_code: str) -> Iterator[PriceData]:
        # No price source for Japanese cards
        return iter([])

    # ── Private helpers ─────────────────────────────────────────────────────

    def _fetch_page(self, set_code: str, page: int) -> Iterator[CardData]:
        """
        Fetch one search-results page and yield CardData for each card found.
        Falls back to an empty iterator on network/parse errors.
        """
        try:
            resp = self.session.post(
                JP_CARD_SEARCH,
                data={
                    "expansion_code": set_code,
                    "pg": page,
                    "search_flag": "true",
                },
                timeout=Config.REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.error("Pokemon JP: request failed for set %s page %d: %s",
                      set_code, page, exc)
            return

        soup = BeautifulSoup(resp.text, "lxml")
        yield from self._parse_results(soup, set_code)

    def _parse_results(self, soup: BeautifulSoup, set_code: str) -> Iterator[CardData]:
        """
        Extract card data from a search-result page.

        pokemon-card.com renders results as <li class="c-card-list__item"> blocks
        each containing a link to the card detail page.  We pull what we can
        from the listing and optionally follow the detail link for richer data.
        """
        items = soup.select("li.c-card-list__item")

        for item in items:
            try:
                yield self._parse_card_item(item, set_code)
            except Exception as exc:
                log.warning("Pokemon JP: failed to parse card item: %s", exc)
                continue

    def _parse_card_item(self, item, set_code: str) -> CardData:
        # Thumbnail / link
        link_tag = item.find("a", href=True)
        detail_url = JP_BASE + link_tag["href"] if link_tag else ""

        img_tag = item.find("img")
        image_url = img_tag.get("src", "") if img_tag else ""
        if image_url and image_url.startswith("/"):
            image_url = JP_BASE + image_url

        # Card name (usually in .c-card-list__name or similar)
        name_tag = (
            item.select_one(".c-card-list__name")
            or item.select_one(".card-name")
            or item.find("p")
        )
        name = name_tag.get_text(strip=True) if name_tag else ""

        # Card number — often embedded in alt text or data attributes
        number = ""
        if img_tag:
            alt = img_tag.get("alt", "")
            # alt text sometimes is "SET-001" style
            if "-" in alt:
                number = alt.split("-")[-1].lstrip("0") or alt.split("-")[-1]
        data_num = item.get("data-number", "")
        if data_num:
            number = data_num

        # Rarity — look for rarity icon alt text
        rarity_img = item.select_one("img.c-card__rarity, img[class*='rarity']")
        rarity = rarity_img.get("alt", "") if rarity_img else ""

        # Set name — try to pull from a data attribute or nearby text
        set_name_tag = item.select_one(".expansion-name, [data-expansion]")
        set_name = (
            set_name_tag.get_text(strip=True) if set_name_tag
            else set_code
        )

        card: CardData = {
            "game": self.GAME,
            "set_code": set_code,
            "set_name": set_name,
            "number": number,
            "variant": "normal",
            "language": self.LANGUAGE,
            "name": name,
            "rarity": rarity,
            "image_url": image_url,
            "illustrator": "",
            "card_type": "",
            "subtype": "",
            "hp": "",
            "evolves_from": "",
            "series": "",
            "release_date": "",
            "set_total": None,
            "price_usd": None,
            "price_usd_low": None,
            "price_usd_high": None,
        }

        # Optionally enrich from detail page when we have a URL
        if detail_url:
            self._enrich_from_detail(card, detail_url)

        return card

    def _enrich_from_detail(self, card: CardData, url: str) -> None:
        """
        Follow the card detail URL and pull additional fields:
        illustrator, hp, card_type, subtype, evolves_from, number, set_name.
        Silently skips on any error so the card is still returned.
        """
        try:
            time.sleep(Config.REQUEST_DELAY)
            resp = self.session.get(url, timeout=Config.REQUEST_TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException:
            return

        soup = BeautifulSoup(resp.text, "lxml")

        # Illustrator — label "イラストレーター" (illustrator)
        for row in soup.select("dl.c-card__info dt, table.card-detail-table th"):
            label = row.get_text(strip=True)
            sibling = row.find_next_sibling()
            if sibling:
                value = sibling.get_text(strip=True)
                if "イラスト" in label:
                    card["illustrator"] = value
                elif "HP" in label:
                    card["hp"] = value
                elif "タイプ" in label or "Type" in label.lower():
                    card["card_type"] = value
                elif "サブタイプ" in label or "規格" in label:
                    card["subtype"] = value
                elif "進化" in label:
                    card["evolves_from"] = value
                elif "レギュレーション" in label:
                    card["subtype"] = (
                        (card.get("subtype") or "") + f" / {value}"
                    ).strip(" /")

        # Card number — look for the canonical "SET-NNN" pattern
        num_tag = soup.select_one(".c-card__num, .card-number, [data-number]")
        if num_tag:
            raw = num_tag.get_text(strip=True).replace("\u00a0", "")
            if "/" in raw:
                number_part = raw.split("/")[0].strip()
                total_part = raw.split("/")[1].strip()
                card["number"] = number_part.lstrip("0") or number_part
                try:
                    card["set_total"] = int(total_part)
                except ValueError:
                    pass
            elif raw:
                card["number"] = raw

        # Expansion / set name
        exp_tag = soup.select_one(".expansion-name, .c-card__expansion")
        if exp_tag:
            card["set_name"] = exp_tag.get_text(strip=True)

        # Rarity if not already populated
        if not card.get("rarity"):
            rarity_tag = soup.select_one(".c-card__rarity img, img[alt*='★'], img[alt*='◆']")
            if rarity_tag:
                card["rarity"] = rarity_tag.get("alt", "")
