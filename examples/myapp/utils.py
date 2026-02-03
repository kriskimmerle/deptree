"""Utility functions."""
import re


def slugify(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def validate_email(email):
    return '@' in email and '.' in email.split('@')[1]


def format_date(dt):
    return dt.strftime("%Y-%m-%d")
