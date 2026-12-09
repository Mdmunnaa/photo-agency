from django import template

register = template.Library()


@register.filter
def initials(user):
    """Two letters for an avatar: first and last name, else the start of the email."""
    if not user:
        return "?"
    first, last = (user.first_name or "").strip(), (user.last_name or "").strip()
    if first and last:
        return (first[0] + last[0]).upper()
    if first:
        return first[:2].upper()
    name = (user.email or user.get_username() or "?").split("@")[0]
    return name[:2].upper()


@register.filter
def display_name(user):
    if not user:
        return "Someone"
    return user.get_full_name() or user.email or user.get_username()


@register.filter
def locked_for(attachment, user):
    return attachment.locked_for(user)
