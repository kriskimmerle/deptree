"""Caching utilities."""
from myapp.config import CACHE_TTL
from myapp.models import User  # Creates cycle: cache -> models -> config, cache -> models
from functools import wraps


_cache = {}


def cached(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        key = (func.__name__, args, tuple(kwargs.items()))
        if key not in _cache:
            _cache[key] = func(*args, **kwargs)
        return _cache[key]
    return wrapper
