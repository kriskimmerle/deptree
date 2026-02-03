"""Business logic services."""
from myapp.models import User, Post
from myapp.utils import validate_email
from myapp.cache import cached


@cached
def get_user(user_id):
    return User("test", "test@example.com")


def create_post(data):
    return Post(data["title"], data["author"])
