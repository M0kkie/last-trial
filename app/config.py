import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'game.db'}",
    )
    REDIS_URL = os.environ.get("REDIS_URL", "")
    SOCKETIO_ASYNC_MODE = os.environ.get("SOCKETIO_ASYNC_MODE", "threading")
    ROOMS_CACHE_TTL = int(os.environ.get("ROOMS_CACHE_TTL", "2"))
    GAME_VERSION = os.environ.get("GAME_VERSION", "0.2.0-island")
