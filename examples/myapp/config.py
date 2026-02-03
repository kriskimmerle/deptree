"""Application configuration."""
import os
from myapp.cache import cached  # Circular: config -> cache -> models -> config

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///app.db")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret")
CACHE_TTL = int(os.environ.get("CACHE_TTL", "300"))


@cached
def get_setting(key):
    return os.environ.get(key)
