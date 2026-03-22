"""
Flask web UI routes.

Route map:
  GET  /                                     Dashboard — all games + sets
  GET  /game/<game>/set/<set_code>           Set detail — card table
  GET  /game/<game>/set/<set_code>/scrape    Trigger a manual set scrape
  GET  /card/<id>/edit                       Card edit form
  POST /card/<id>/edit                       Save card edits
  GET  /api/run/<run_id>/status              Poll scrape progress (JSON)
  POST /api/export/<game>                    Re-export CSVs for a game
"""
from __future__ import annotations

import logging

from flask import (
    Blueprint, current_app, flash, jsonify,
    redirect, render_template, request, url_for,
)

from app.extensions import db
from app.models.card import Card
from app.models.scrape_log import ScrapeRun
from app.scrapers.registry import list_games

log = logging.getLogger(__name__)

bp = Blueprint("web", __name__)

# ── Editable card fields (shown in the edit form) ────────────────────────────
EDITABLE_FIELDS = [
    ("number",      "Card Number"),
    ("name",        "Name"),
    ("rarity",      "Rarity"),
    ("image_url",   "Image URL"),
    ("illustrator", "Illustrator"),
    ("card_type",   "Card Type"),
    ("subtype",     "Subtype"),
    ("hp",          "HP"),
    ("evolves_from","Evolves From"),
    ("variant",     "Variant"),
    ("price_usd",   "Price (USD)"),
    ("price_usd_low",  "Price Low (USD)"),
    ("price_usd_high", "Price High (USD)"),
]


# ── Dashboard ─────────────────────────────────────────────────────────────────

@bp.route("/")
def index():
    games_data = {}
    for game in list_games():
        sets = (
            db.session.query(
                Card.set_code,
                Card.set_name,
                db.func.count(db.distinct(Card.number)).label("card_count"),
                db.func.count(Card.id).label("row_count"),
            )
            .filter(Card.game == game)
            .group_by(Card.set_code)
            .order_by(Card.set_code)
            .all()
        )
        last_run = (
            ScrapeRun.query
            .filter_by(game=game)
            .order_by(ScrapeRun.started_at.desc())
            .first()
        )
        recent_runs = (
            ScrapeRun.query
            .filter_by(game=game)
            .order_by(ScrapeRun.started_at.desc())
            .limit(5)
            .all()
        )
        games_data[game] = {
            "sets": sets,
            "last_run": last_run,
            "recent_runs": recent_runs,
        }

    return render_template("index.html", games=games_data)


# ── Set detail ────────────────────────────────────────────────────────────────

@bp.route("/game/<game>/set/<set_code>")
def set_detail(game: str, set_code: str):
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    search = request.args.get("q", "").strip()

    query = Card.query.filter_by(game=game, set_code=set_code)
    if search:
        query = query.filter(
            db.or_(
                Card.name.ilike(f"%{search}%"),
                Card.number.ilike(f"%{search}%"),
                Card.rarity.ilike(f"%{search}%"),
            )
        )
    query = query.order_by(
        db.cast(Card.number, db.String).asc(),
        Card.variant.asc(),
    )

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    # Last run for this set
    last_run = (
        ScrapeRun.query
        .filter_by(game=game, set_code=set_code)
        .order_by(ScrapeRun.started_at.desc())
        .first()
    )

    return render_template(
        "set_detail.html",
        game=game,
        set_code=set_code,
        pagination=pagination,
        cards=pagination.items,
        last_run=last_run,
        search=search,
        per_page=per_page,
    )


# ── Card edit ─────────────────────────────────────────────────────────────────

@bp.route("/card/<int:card_id>/edit", methods=["GET", "POST"])
def card_edit(card_id: int):
    card = db.session.get(Card, card_id)
    if card is None:
        flash("Card not found.", "error")
        return redirect(url_for("web.index"))

    if request.method == "POST":
        from app.services.card_service import manual_update_card
        updates: dict = {}
        for field, _ in EDITABLE_FIELDS:
            if field in request.form:
                updates[field] = {
                    "value": request.form[field],
                    "override": f"lock_{field}" in request.form,
                }
        try:
            manual_update_card(card_id, updates)
            flash(f"Card #{card.number} {card.name} updated.", "success")
        except Exception as exc:
            flash(f"Error saving card: {exc}", "error")
        return redirect(url_for("web.set_detail", game=card.game, set_code=card.set_code))

    return render_template(
        "card_edit.html",
        card=card,
        editable_fields=EDITABLE_FIELDS,
    )


# ── Manual scrape trigger ─────────────────────────────────────────────────────

@bp.route("/game/<game>/set/<set_code>/scrape", methods=["GET", "POST"])
def trigger_set_scrape(game: str, set_code: str):
    from app.services.schedule_service import run_set_scrape_async
    run_id = run_set_scrape_async(game, set_code, current_app._get_current_object())
    flash(f"Scrape started for {game} / {set_code}. Run #{run_id}.", "info")
    return redirect(url_for("web.set_detail", game=game, set_code=set_code))


# ── API: poll scrape run status ───────────────────────────────────────────────

@bp.route("/api/run/<int:run_id>/status")
def run_status(run_id: int):
    run = db.session.get(ScrapeRun, run_id)
    if run is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({
        "id": run.id,
        "status": run.status,
        "run_type": run.run_type,
        "cards_seen": run.cards_seen,
        "cards_new": run.cards_new,
        "cards_updated": run.cards_updated,
        "cards_skipped": run.cards_skipped,
        "error_msg": run.error_msg,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_seconds": run.duration_seconds,
    })


# ── API: re-export CSVs ────────────────────────────────────────────────────────

@bp.route("/api/export/<game>", methods=["POST"])
def export_game(game: str):
    from app.services.csv_service import export_all_sets
    try:
        set_paths, combined = export_all_sets(game)
        return jsonify({
            "ok": True,
            "sets_exported": len(set_paths),
            "combined_csv": combined,
        })
    except Exception as exc:
        log.exception("CSV export failed for %s", game)
        return jsonify({"ok": False, "error": str(exc)}), 500
