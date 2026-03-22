"""
APScheduler job definitions.

Scheduled jobs (all times UTC):
  - Weekly  Sun 02:00  Full scrape of Pokemon EN (new sets, all fields)
  - Weekly  Sun 02:30  Full scrape of Pokemon JP
  - Daily   03:00      Pokemon EN price update (price fields only, fast)

All jobs run in the app context and commit via the per-job session pattern.
Long-running scrapes update ScrapeRun rows incrementally so the web UI can
poll progress.

Adding a new game:
  1. Create a function _run_full_scrape("my_game") call
  2. Add scheduler.add_job(...) in register_jobs()
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Optional

from app.config import Config
from app.extensions import db, scheduler
from app.models.scrape_log import ScrapeRun

log = logging.getLogger(__name__)

# Thread-local storage so background scrapes don't share Flask app context
_scrape_lock = threading.Lock()


def _run_full_scrape(game: str, trigger: str = "scheduler", app=None) -> int:
    """
    Full scrape: fetch all sets for the game, upsert all cards and variants,
    then export CSVs.  Returns the ScrapeRun.id for the web UI to poll.
    """
    from app.scrapers.registry import get_scraper
    from app.services.card_service import upsert_card
    from app.services.csv_service import export_all_sets

    ctx = app.app_context() if app else _noop_ctx()
    with ctx:
        run = ScrapeRun(
            game=game,
            set_code=None,
            trigger=trigger,
            run_type="full",
            status="running",
            started_at=datetime.utcnow(),
        )
        db.session.add(run)
        db.session.commit()
        run_id = run.id

        try:
            scraper = get_scraper(game)
            sets = scraper.list_sets()
            log.info("[%s] full scrape starting — %d sets", game, len(sets))

            for set_info in sets:
                sc = set_info["set_code"]
                for card_data in scraper.scrape_set(sc):
                    result, _ = upsert_card(card_data)
                    run.cards_seen += 1
                    if result == "created":
                        run.cards_new += 1
                    elif result == "updated":
                        run.cards_updated += 1
                    else:
                        run.cards_skipped += 1

                # Commit incrementally to keep memory bounded
                db.session.commit()

            export_all_sets(game)
            run.status = "success"
            log.info(
                "[%s] full scrape done — seen=%d new=%d updated=%d",
                game, run.cards_seen, run.cards_new, run.cards_updated,
            )

        except Exception as exc:
            log.exception("[%s] full scrape failed", game)
            run.status = "error"
            run.error_msg = str(exc)

        finally:
            run.finished_at = datetime.utcnow()
            db.session.commit()

    return run_id


def _run_price_update(game: str, trigger: str = "scheduler", app=None) -> int:
    """
    Price-only update: iterates all sets, updates price fields only.
    Faster than a full scrape; respects override_fields for price_usd.
    """
    from app.scrapers.registry import get_scraper
    from app.services.card_service import upsert_card
    from app.services.csv_service import export_all_sets

    ctx = app.app_context() if app else _noop_ctx()
    with ctx:
        run = ScrapeRun(
            game=game,
            set_code=None,
            trigger=trigger,
            run_type="prices",
            status="running",
            started_at=datetime.utcnow(),
        )
        db.session.add(run)
        db.session.commit()
        run_id = run.id

        try:
            scraper = get_scraper(game)
            sets = scraper.list_sets()
            log.info("[%s] price update starting — %d sets", game, len(sets))

            for set_info in sets:
                for price_data in scraper.scrape_prices(set_info["set_code"]):
                    result, _ = upsert_card(price_data, price_only=True)
                    run.cards_seen += 1
                    if result == "updated":
                        run.cards_updated += 1
                    elif result == "skipped":
                        run.cards_skipped += 1
                db.session.commit()

            export_all_sets(game)
            run.status = "success"
            log.info(
                "[%s] price update done — seen=%d updated=%d skipped=%d",
                game, run.cards_seen, run.cards_updated, run.cards_skipped,
            )

        except Exception as exc:
            log.exception("[%s] price update failed", game)
            run.status = "error"
            run.error_msg = str(exc)

        finally:
            run.finished_at = datetime.utcnow()
            db.session.commit()

    return run_id


def _run_set_scrape(
    game: str,
    set_code: str,
    trigger: str = "manual",
    app=None,
) -> int:
    """
    Scrape a single specific set.  Used by manual web UI triggers.
    Returns ScrapeRun.id.
    """
    from app.scrapers.registry import get_scraper
    from app.services.card_service import upsert_card
    from app.services.csv_service import export_set, export_all_sets

    ctx = app.app_context() if app else _noop_ctx()
    with ctx:
        run = ScrapeRun(
            game=game,
            set_code=set_code,
            trigger=trigger,
            run_type="set",
            status="running",
            started_at=datetime.utcnow(),
        )
        db.session.add(run)
        db.session.commit()
        run_id = run.id

        try:
            scraper = get_scraper(game)
            log.info("[%s] set scrape starting — %s", game, set_code)

            for card_data in scraper.scrape_set(set_code):
                result, _ = upsert_card(card_data)
                run.cards_seen += 1
                if result == "created":
                    run.cards_new += 1
                elif result == "updated":
                    run.cards_updated += 1
                else:
                    run.cards_skipped += 1

            db.session.commit()
            export_set(game, set_code)
            export_all_sets(game)

            run.status = "success"
            log.info(
                "[%s/%s] set scrape done — seen=%d new=%d",
                game, set_code, run.cards_seen, run.cards_new,
            )

        except Exception as exc:
            log.exception("[%s/%s] set scrape failed", game, set_code)
            run.status = "error"
            run.error_msg = str(exc)

        finally:
            run.finished_at = datetime.utcnow()
            db.session.commit()

    return run_id


def run_set_scrape_async(game: str, set_code: str, app) -> int:
    """
    Launch _run_set_scrape in a daemon thread (for web UI triggers).
    Returns the ScrapeRun id immediately so the UI can poll status.

    We create the ScrapeRun row synchronously before spawning the thread
    so the caller always gets a valid run_id.
    """
    run = ScrapeRun(
        game=game,
        set_code=set_code,
        trigger="manual",
        run_type="set",
        status="running",
        started_at=datetime.utcnow(),
    )
    db.session.add(run)
    db.session.commit()
    run_id = run.id

    def _worker():
        from app.scrapers.registry import get_scraper
        from app.services.card_service import upsert_card
        from app.services.csv_service import export_set, export_all_sets
        with app.app_context():
            run_obj = db.session.get(ScrapeRun, run_id)
            try:
                scraper = get_scraper(game)
                for card_data in scraper.scrape_set(set_code):
                    result, _ = upsert_card(card_data)
                    run_obj.cards_seen += 1
                    if result == "created":
                        run_obj.cards_new += 1
                    elif result == "updated":
                        run_obj.cards_updated += 1
                    else:
                        run_obj.cards_skipped += 1
                db.session.commit()
                export_set(game, set_code)
                export_all_sets(game)
                run_obj.status = "success"
            except Exception as exc:
                log.exception("Async set scrape failed [%s/%s]", game, set_code)
                run_obj.status = "error"
                run_obj.error_msg = str(exc)
            finally:
                run_obj.finished_at = datetime.utcnow()
                db.session.commit()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return run_id


def register_jobs(app) -> None:
    """
    Register all APScheduler cron jobs.
    Called once from the Flask app factory.
    """
    # ── Weekly full scrapes (Sunday overnight) ─────────────────────────────
    scheduler.add_job(
        func=lambda: _run_full_scrape("pokemon_en", trigger="scheduler", app=app),
        trigger="cron",
        day_of_week=Config.WEEKLY_SCRAPE_DAY,
        hour=Config.WEEKLY_SCRAPE_HOUR,
        minute=0,
        id="weekly_full_pokemon_en",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        func=lambda: _run_full_scrape("pokemon_jp", trigger="scheduler", app=app),
        trigger="cron",
        day_of_week=Config.WEEKLY_SCRAPE_DAY,
        hour=Config.WEEKLY_SCRAPE_HOUR,
        minute=30,
        id="weekly_full_pokemon_jp",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # ── Daily Pokemon EN price update ──────────────────────────────────────
    scheduler.add_job(
        func=lambda: _run_price_update("pokemon_en", trigger="scheduler", app=app),
        trigger="cron",
        hour=Config.DAILY_PRICE_HOUR,
        minute=0,
        id="daily_price_pokemon_en",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    log.info("APScheduler jobs registered")


class _noop_ctx:
    """Fallback context manager when no app is provided (testing)."""
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
