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


@register.filter
def time_left(deadline):
    """'5 h 20 m left', '2 d 4 h left' or 'Overdue 3 h 5 m' (the page keeps it up to date)."""
    from django.utils import timezone

    if not deadline:
        return ""
    seconds = int((deadline - timezone.now()).total_seconds())
    minutes = abs(seconds) // 60
    days, hours, mins = minutes // 1440, (minutes % 1440) // 60, minutes % 60
    if days:
        text = f"{days} d {hours} h"
    elif hours:
        text = f"{hours} h {mins} m"
    else:
        text = f"{mins} m"
    return f"Overdue {text}" if seconds < 0 else f"{text} left"


@register.filter
def deadline_state(deadline):
    """CSS state for a deadline: overdue, soon (under 6 hours), today (under 24 hours)."""
    from django.utils import timezone

    if not deadline:
        return ""
    seconds = (deadline - timezone.now()).total_seconds()
    return "is-overdue" if seconds < 0 else "is-soon" if seconds < 6 * 3600 else "is-today" if seconds < 86400 else ""


@register.filter
def step_now(steps):
    """The short progress line on phones: 'Next: Advance paid (step 3 of 5)', or 'All done'."""
    steps = list(steps or [])
    for i, (label, state) in enumerate(steps, 1):
        if state == "current":
            return f"Next: {label} (step {i} of {len(steps)})"
    return "All done" if steps else ""


@register.filter
def editable_by(message, user):
    """True while the user can still change or delete their own message."""
    return message.can_edit(user)
