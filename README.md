# TCG Data Scraper

Automated scraper that collects Trading Card Game data and exports it as CSV files for import into **TCGHoard**.

## Features

- **Pokemon TCG English** — via [pokemontcg.io](https://pokemontcg.io) API with full variant support (normal, holofoil, reverse holo, 1st edition, etc.)
- **Pokemon TCG Japanese** — scraped from pokemon-card.com
- **Extensible** — add new games by subclassing `BaseScraper` and registering in `registry.py`
- **Scheduled scrapes** — weekly new-set checks, daily Pokemon EN price updates (overnight)
- **Manual override protection** — fields edited via the web UI are locked and never overwritten by scrapers
- **Web UI** — browse sets, edit card data, trigger manual re-scrapes
- **Docker** — single container, volume-mounted CSV output folder

## CSV Output Schema

| Column | Required | Notes |
|--------|----------|-------|
| `number` | ✅ | Card number within set |
| `name` | ✅ | Card name |
| `rarity` | ✅ | Rarity string |
| `image_url` | ✅ | Full-size card image |
| `set_code` | ✅ | Set identifier |
| `set_name` | ✅ | Full set name |
| `illustrator` | ⭐ preferred | Card artist |
| `card_type` | ⭐ preferred | Supertype (Pokémon / Trainer / Energy) |
| `subtype` | ⭐ preferred | Subtypes, comma-separated |
| `variant` | ⭐ preferred | Print variant (normal / holofoil / reverse_holofoil / …) |
| `hp` | optional | HP value (Pokémon cards) |
| `evolves_from` | optional | Evolution chain |
| `price_usd` | optional | Market price (Pokemon EN only, updated daily) |
| `price_usd_low` | optional | Low price |
| `price_usd_high` | optional | High price |
| `series` | optional | Series name (e.g. Scarlet & Violet) |
| `release_date` | optional | Set release date |
| `set_total` | optional | Total cards in print run |
| `language` | ✅ | `en` / `jp` |
| `game` | ✅ | `pokemon_en` / `pokemon_jp` |
| `last_updated` | ✅ | ISO 8601 timestamp |

Output location: `output/<game>/<set_code>.csv` + `output/<game>/<game>_all.csv`

## Quick Start

```bash
cp .env.example .env
# Edit .env — add POKEMON_TCG_API_KEY for higher rate limits (optional)

docker compose up -d
```

Open **http://localhost:5000** for the web UI.

## First Run

New sets won't appear automatically until the weekly scraper runs (Sunday 02:00 UTC).
To import all sets immediately, use the **Re-scrape** button on the dashboard for each game,
or trigger scrapes via the set detail pages.

## Schedule (UTC)

| Job | Time | Description |
|-----|------|-------------|
| Weekly full scrape — Pokemon EN | Sun 02:00 | Fetches all sets, all cards, all variants |
| Weekly full scrape — Pokemon JP | Sun 02:30 | Scrapes all sets from pokemon-card.com |
| Daily price update — Pokemon EN | Daily 03:00 | Updates `price_usd` fields only |

## Manual Override Protection

When you edit a card field in the web UI and tick **Lock**, that field is added to the card's
`override_fields` list. Scraper runs will **skip** writing any locked field, preserving your
manual value indefinitely.

To allow a scraper to update a field again, edit the card and un-tick the **Lock** checkbox.

## Adding a New Game

1. Create `app/scrapers/<game>.py` subclassing `BaseScraper`
2. Implement `list_sets()`, `scrape_set()`, and optionally `scrape_prices()`
3. Register it in `app/scrapers/registry.py`
4. Add APScheduler jobs in `app/services/schedule_service.py`

## Development (without Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # set DATABASE_URL=sqlite:///instance/tcg.db and OUTPUT_DIR=./output
flask run
```
