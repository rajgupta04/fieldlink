"""Role-based access control helpers using Django Groups."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ROLE_SITE_ENGINEER = "Site Engineer"
ROLE_PLANNER = "Planner"
ROLE_PROJECT_MANAGER = "Project Manager"


def user_has_any_role(user, roles: tuple[str, ...]) -> bool:
    """Return True for superusers or users belonging to at least one allowed Group."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return user.groups.filter(name__in=roles).exists()


def role_required(*roles: str):
    """Require authentication and membership in at least one Django Group."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not user_has_any_role(request.user, roles):
                raise PermissionDenied(
                    f"Requires one of the following roles: {', '.join(roles)}."
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
