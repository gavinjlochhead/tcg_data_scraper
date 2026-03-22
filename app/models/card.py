from datetime import datetime

from app.extensions import db


class Card(db.Model):
    """
    A single printable card variant within a TCG set.

    One physical card number may produce multiple rows when it has
    multiple print variants (e.g. normal, holofoil, reverse_holofoil).

    override_fields stores a JSON list of field names that have been
    manually edited via the web UI.  Scraper upserts MUST NOT overwrite
    any field whose name appears in this list.

    Minimum required fields: number, name, rarity, image_url, set_code.
    All other fields are optional but strongly preferred.
    """

    __tablename__ = "cards"

    id = db.Column(db.Integer, primary_key=True)

    # ── Identity (natural composite key) ──────────────────────────────────
    game = db.Column(db.String(32), nullable=False, index=True)
    set_code = db.Column(db.String(64), nullable=False, index=True)
    set_name = db.Column(db.String(256), nullable=False)
    number = db.Column(db.String(32), nullable=False)
    variant = db.Column(db.String(64), nullable=False, default="normal")
    language = db.Column(db.String(8), nullable=False)

    # ── Required fields ────────────────────────────────────────────────────
    name = db.Column(db.String(256), nullable=False)
    rarity = db.Column(db.String(128))
    image_url = db.Column(db.String(1024))

    # ── Preferred optional fields ──────────────────────────────────────────
    illustrator = db.Column(db.String(256))
    card_type = db.Column(db.String(128))   # e.g. "Pokémon", "Trainer", "Energy"
    subtype = db.Column(db.String(256))     # comma-separated subtypes if multiple
    hp = db.Column(db.String(16))
    evolves_from = db.Column(db.String(128))
    series = db.Column(db.String(128))      # e.g. "Sword & Shield", "Scarlet & Violet"
    release_date = db.Column(db.String(32))
    set_total = db.Column(db.Integer)       # total cards printed in set

    # ── Price (updated daily for Pokemon EN) ──────────────────────────────
    price_usd = db.Column(db.Float)
    price_usd_low = db.Column(db.Float)
    price_usd_high = db.Column(db.Float)
    price_updated_at = db.Column(db.DateTime)

    # ── Metadata ───────────────────────────────────────────────────────────
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ── Override protection ────────────────────────────────────────────────
    # JSON list of field names the user has manually edited.
    # Scraper writes are silently skipped for any field listed here.
    override_fields = db.Column(db.JSON, nullable=False, default=list)

    __table_args__ = (
        db.UniqueConstraint(
            "game", "set_code", "number", "variant", "language",
            name="uq_card_identity",
        ),
    )

    # ── Override helpers ───────────────────────────────────────────────────

    def is_overridden(self, field_name: str) -> bool:
        return field_name in (self.override_fields or [])

    def set_override(self, field_name: str) -> None:
        fields = list(self.override_fields or [])
        if field_name not in fields:
            fields.append(field_name)
        self.override_fields = fields

    def clear_override(self, field_name: str) -> None:
        self.override_fields = [
            f for f in (self.override_fields or []) if f != field_name
        ]

    def __repr__(self):
        return f"<Card {self.game} {self.set_code} #{self.number} {self.variant}>"
