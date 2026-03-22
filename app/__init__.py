import logging
import os

from flask import Flask

from app.config import Config
from app.extensions import db, scheduler

log = logging.getLogger(__name__)


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "templates"),
    )
    app.config.from_object(config_class)

    # ── Extensions ─────────────────────────────────────────────────────────
    db.init_app(app)

    with app.app_context():
        # Register models so SQLAlchemy knows about them before create_all
        from app.models import card, scrape_log  # noqa: F401
        db.create_all()

    # ── Blueprints ─────────────────────────────────────────────────────────
    from app.web.routes import bp as web_bp
    app.register_blueprint(web_bp)

    # ── Scheduler ──────────────────────────────────────────────────────────
    from app.services.schedule_service import register_jobs
    register_jobs(app)

    if not scheduler.running:
        scheduler.start()
        log.info("APScheduler started")

    return app
