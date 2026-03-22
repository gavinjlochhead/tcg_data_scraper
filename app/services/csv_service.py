"""
CSV export service.

Reads from the SQLite database and writes CSV files to the output directory.

Output structure:
    output/
      pokemon_en/
        base1.csv          ← one file per set
        base2.csv
        …
        pokemon_en_all.csv ← all sets combined
      pokemon_jp/
        …

CSV columns match the TCGHoard import schema.  All columns are always
present; missing values are written as empty strings.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

import pandas as pd

from app.config import Config
from app.extensions import db
from app.models.card import Card

log = logging.getLogger(__name__)

# Column order for the exported CSVs — this is the TCGHoard import schema.
CSV_COLUMNS = [
    "number",
    "name",
    "rarity",
    "image_url",
    "set_code",
    "set_name",
    "illustrator",
    "card_type",
    "subtype",
    "hp",
    "evolves_from",
    "variant",
    "price_usd",
    "price_usd_low",
    "price_usd_high",
    "series",
    "release_date",
    "set_total",
    "language",
    "game",
    "last_updated",
]


def _cards_to_df(cards: list[Card]) -> pd.DataFrame:
    if not cards:
        return pd.DataFrame(columns=CSV_COLUMNS)

    rows = []
    for c in cards:
        rows.append({
            "number": c.number or "",
            "name": c.name or "",
            "rarity": c.rarity or "",
            "image_url": c.image_url or "",
            "set_code": c.set_code or "",
            "set_name": c.set_name or "",
            "illustrator": c.illustrator or "",
            "card_type": c.card_type or "",
            "subtype": c.subtype or "",
            "hp": c.hp or "",
            "evolves_from": c.evolves_from or "",
            "variant": c.variant or "normal",
            "price_usd": c.price_usd,
            "price_usd_low": c.price_usd_low,
            "price_usd_high": c.price_usd_high,
            "series": c.series or "",
            "release_date": c.release_date or "",
            "set_total": c.set_total,
            "language": c.language or "",
            "game": c.game or "",
            "last_updated": (
                c.last_updated.strftime("%Y-%m-%dT%H:%M:%SZ")
                if c.last_updated else ""
            ),
        })

    df = pd.DataFrame(rows, columns=CSV_COLUMNS)
    # Sort for consistent output
    df = df.sort_values(
        ["set_code", "number", "variant"],
        key=lambda col: col.astype(str),
    ).reset_index(drop=True)
    return df


def _write_csv(df: pd.DataFrame, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")
    log.info("Wrote %d rows → %s", len(df), path)


def export_set(game: str, set_code: str) -> str:
    """
    Export a single set's cards to <output_dir>/<game>/<set_code>.csv.
    Returns the output file path.
    """
    cards = (
        Card.query
        .filter_by(game=game, set_code=set_code)
        .order_by(Card.number, Card.variant)
        .all()
    )
    df = _cards_to_df(cards)
    path = os.path.join(Config.OUTPUT_DIR, game, f"{set_code}.csv")
    _write_csv(df, path)
    return path


def export_all_sets(game: str) -> tuple[list[str], str]:
    """
    Export every set for a game individually, plus a combined CSV.
    Returns (list_of_set_csv_paths, combined_csv_path).
    """
    set_codes: list[str] = [
        row[0]
        for row in (
            db.session.query(Card.set_code)
            .filter(Card.game == game)
            .distinct()
            .order_by(Card.set_code)
            .all()
        )
    ]

    set_paths = []
    for sc in set_codes:
        path = export_set(game, sc)
        set_paths.append(path)

    # Combined CSV
    all_cards = (
        Card.query
        .filter_by(game=game)
        .order_by(Card.set_code, Card.number, Card.variant)
        .all()
    )
    df_all = _cards_to_df(all_cards)
    combined_path = os.path.join(Config.OUTPUT_DIR, game, f"{game}_all.csv")
    _write_csv(df_all, combined_path)

    log.info("Exported %d sets + combined CSV for %s", len(set_codes), game)
    return set_paths, combined_path


def export_all_games() -> None:
    """Export CSVs for every registered game."""
    from app.scrapers.registry import list_games
    for game in list_games():
        export_all_sets(game)
