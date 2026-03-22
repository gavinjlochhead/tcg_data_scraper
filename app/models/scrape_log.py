from datetime import datetime

from app.extensions import db


class ScrapeRun(db.Model):
    """Audit log for every scrape run (scheduled or manual)."""

    __tablename__ = "scrape_runs"

    id = db.Column(db.Integer, primary_key=True)

    game = db.Column(db.String(32), nullable=False, index=True)
    set_code = db.Column(db.String(64))          # None means full-game scrape
    trigger = db.Column(db.String(16))            # "scheduler" | "manual"
    run_type = db.Column(db.String(16))           # "full" | "prices" | "set"

    status = db.Column(db.String(16), default="running")
    # "running" | "success" | "error"

    cards_seen = db.Column(db.Integer, default=0)
    cards_new = db.Column(db.Integer, default=0)
    cards_updated = db.Column(db.Integer, default=0)
    cards_skipped = db.Column(db.Integer, default=0)
    error_msg = db.Column(db.Text)

    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    finished_at = db.Column(db.DateTime)

    @property
    def duration_seconds(self):
        if self.finished_at and self.started_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None

    def __repr__(self):
        return f"<ScrapeRun {self.game} {self.run_type} {self.status}>"
