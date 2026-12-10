from django import template

from apps.access_control.policies.approvals import has_approval_access

register = template.Library()


@register.simple_tag
def user_has_approval_access(user) -> bool:
    return has_approval_access(user)
