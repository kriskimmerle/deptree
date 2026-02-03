"""Authentication module."""
from myapp.models import User
from myapp.services import get_user  # Creates a circular dep: auth -> services -> models -> auth?
import jwt  # External dependency


def require_login(func):
    def wrapper(request):
        token = request.headers.get("Authorization")
        user = get_user(request.user_id)
        return func(request)
    return wrapper


def verify_token(token):
    return jwt.decode(token, "secret", algorithms=["HS256"])
