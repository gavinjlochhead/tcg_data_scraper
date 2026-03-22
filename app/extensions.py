"""
Singleton instances to avoid circular imports.
Import these from here everywhere — never instantiate them twice.
"""
from flask_sqlalchemy import SQLAlchemy
from apscheduler.schedulers.background import BackgroundScheduler

db = SQLAlchemy()
scheduler = BackgroundScheduler(timezone="UTC")
