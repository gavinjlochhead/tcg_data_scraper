"""
Card upsert service.

This is the single choke-point through which ALL scraper writes must pass.
It enforces the manual-override protection contract: any field whose name
appears in card.override_fields is silently preserved as the user set it,
regardless of what the scraper provides.

Two write paths exist:
  upsert_card(data)                   — full card upsert (all scraper fields)
  upsert_card(data, price_only=True)  — price-only update (price_usd* fields)
  manual_update_card(id, updates)     — web UI edit (marks overrides)
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from app.extensions import db
from app.models.card import Card

log = logging.getLogger(__name__)

# Fields a scraper is allowed to update on an existing row.
# Fields not listed here are set on creation only, never updated by scrapers.
SCRAPER_UPDATABLE: set[str] = {
    "name", "rarity", "image_url", "illustrator", "card_type", "subtype",
    "hp", "evolves_from", "series", "release_date", "set_name", "set_total",
    "price_usd", "price_usd_low", "price_usd_high",
}

PRICE_FIELDS: set[str] = {"price_usd", "price_usd_low", "price_usd_high"}

# All columns that may exist in incoming CardData dicts
CARD_COLUMNS: set[str] = {
    "game", "set_code", "set_name", "number", "variant", "language",
    "name", "rarity", "image_url", "illustrator", "card_type", "subtype",
    "hp", "evolves_from", "series", "release_date", "set_total",
    "price_usd", "price_usd_low", "price_usd_high",
}

Result = Literal["created", "updated", "skipped"]


def upsert_card(data: dict, price_only: bool = False) -> tuple[Result, Card]:
    """
    Insert or update a Card row, respecting override_fields.

    Returns a tuple of (result_label, card_instance) where result_label is
    "created", "updated", or "skipped".

    If price_only=True only PRICE_FIELDS are considered for update —
    all other fields are left untouched even if they differ.
    """
    card = Card.query.filter_by(
        game=data.get("game"),
        set_code=data.get("set_code"),
        number=data.get("number"),
        variant=data.get("variant", "normal"),
        language=data.get("language"),
    ).first()

    writable_fields = PRICE_FIELDS if price_only else SCRAPER_UPDATABLE

    if card is None:
        # New card — write all recognised fields
        init_kwargs = {
            k: v for k, v in data.items()
            if k in CARD_COLUMNS
        }
        init_kwargs.setdefault("variant", "normal")
        init_kwargs.setdefault("override_fields", [])
        card = Card(**init_kwargs)
        card.created_at = datetime.utcnow()
        card.last_updated = datetime.utcnow()
        if price_only:
            card.price_updated_at = datetime.utcnow()
        db.session.add(card)
        return "created", card

    # Existing card — only write allowed fields that aren't overridden
    changed = False
    for field in writable_fields:
        if field not in data:
            continue
        if card.is_overridden(field):
            continue
        new_val = data[field]
        old_val = getattr(card, field, None)
        if old_val != new_val:
            setattr(card, field, new_val)
            changed = True

    if changed:
        card.last_updated = datetime.utcnow()
        if price_only:
            card.price_updated_at = datetime.utcnow()
        return "updated", card

    return "skipped", card


def manual_update_card(card_id: int, field_updates: dict[str, dict]) -> Card:
    """
    Apply user-supplied edits from the web UI.

    field_updates format:
        {
            "rarity": {"value": "Rare Holo", "override": True},
            "price_usd": {"value": "12.50", "override": False},
        }

    When override=True (the default) the field is added to override_fields,
    protecting it from future scraper writes.
    When override=False the field is removed from override_fields (unlocked).
    """
    card = db.session.get(Card, card_id)
    if card is None:
        raise ValueError(f"Card {card_id} not found")

    editable_fields = {
        "name", "rarity", "image_url", "illustrator", "card_type",
        "subtype", "hp", "evolves_from", "variant",
        "price_usd", "price_usd_low", "price_usd_high",
    }

    for field, payload in field_updates.items():
        if field not in editable_fields:
            log.warning("manual_update_card: ignoring unknown field %r", field)
            continue

        raw_value = payload.get("value")
        should_override: bool = payload.get("override", True)

        # Type coercion
        if field in {"price_usd", "price_usd_low", "price_usd_high"}:
            try:
                value = float(raw_value) if raw_value not in (None, "") else None
            except (TypeError, ValueError):
                value = None
        elif field == "set_total":
            try:
                value = int(raw_value) if raw_value not in (None, "") else None
            except (TypeError, ValueError):
                value = None
        else:
            value = raw_value if raw_value != "" else None

        setattr(card, field, value)

        if should_override:
            card.set_override(field)
        else:
            card.clear_override(field)

    card.last_updated = datetime.utcnow()
    db.session.commit()
    return card
