"""Database models."""
from myapp.config import DATABASE_URL
from myapp.utils import slugify


class User:
    def __init__(self, name, email):
        self.name = name
        self.email = email
        self.slug = slugify(name)


class Post:
    def __init__(self, title, author):
        self.title = title
        self.author = author
        self.slug = slugify(title)
