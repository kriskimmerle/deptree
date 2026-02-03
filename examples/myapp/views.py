"""View handlers."""
from myapp.models import User, Post
from myapp.services import get_user, create_post
from myapp.auth import require_login


def homepage(request):
    users = get_user(request.user_id)
    return {"users": users}


@require_login
def new_post(request):
    post = create_post(request.body)
    return {"post": post}
