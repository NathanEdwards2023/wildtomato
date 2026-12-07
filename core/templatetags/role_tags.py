from django import template

from core.roles import has_role

register = template.Library()


@register.filter
def in_role(user, role):
    """Check whether a user belongs to the specified application role."""
    return has_role(user, role)