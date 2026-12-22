"""
Limits that keep the public parts of the site safe:

- Log-ins (client portal and /admin/): 8 wrong passwords for one name or email, or 40 from one IP,
  and log-ins wait 15 minutes, even with the right password.
- Password-reset emails: 3 an hour per address, 15 per IP.
- Public forms (contact, sign-up, free test): 10 an hour per IP, a hidden field people never see
  but form-filling robots do, and a signed time stamp: a form sent within 2 seconds of being
  shown, or without the stamp, is a robot's.
"""
from datetime import timedelta

from django import forms
from django.core import signing
from django.utils import timezone

WINDOW = timedelta(minutes=15)
HOUR = timedelta(hours=1)
LIMITS = {
    "login-name": (8, WINDOW), "login-ip": (40, WINDOW),
    "reset-email": (3, HOUR), "reset-ip": (15, HOUR),
    "form-ip": (10, HOUR),
}
TOO_MANY_LOGINS = "Too many tries. Wait 15 minutes and try again, or reset your password."


def client_ip(request):
    if request is None:
        return ""
    return (request.headers.get("CF-Connecting-IP") or request.META.get("REMOTE_ADDR") or "")[:64]


def _keys(kind, request, name=None):
    keys = []
    if name is not None:
        keys.append(f"{kind}-{'name' if kind == 'login' else 'email'}:{(name or '').strip().lower()}"[:200])
    ip = client_ip(request)
    if ip:
        keys.append(f"{kind}-ip:{ip}")
    return keys


def _over(keys):
    from .models import LoginAttempt

    now = timezone.now()
    for key in keys:
        limit, window = LIMITS[key.split(":", 1)[0]]
        if LoginAttempt.objects.filter(key=key, at__gte=now - window).count() >= limit:
            return True
    return False


def _note(keys):
    import random

    from .models import LoginAttempt

    LoginAttempt.objects.bulk_create([LoginAttempt(key=key) for key in keys])
    if random.random() < 0.05:  # this Worker has no hourly job, so old notes go now and then
        clean_old()


def login_blocked(request, name):
    return _over(_keys("login", request, name))


def login_failed(request, name):
    _note(_keys("login", request, name))


def login_worked(name):
    from .models import LoginAttempt

    LoginAttempt.objects.filter(key=f"login-name:{(name or '').strip().lower()}"[:200]).delete()


def reset_allowed(request, email):
    keys = _keys("reset", request, email)
    if _over(keys):
        return False
    _note(keys)
    return True


def form_allowed(request):
    keys = _keys("form", request)
    if _over(keys):
        return False
    _note(keys)
    return True


def clean_old():
    from .models import LoginAttempt

    deleted, _ = LoginAttempt.objects.filter(at__lt=timezone.now() - HOUR).delete()
    return deleted


class LimitedLogin:
    """For AuthenticationForm subclasses: the limits above around Django's own password check."""

    def clean(self):
        name = (self.cleaned_data.get("username") or "").strip()
        if name and self.request is not None and login_blocked(self.request, name):
            raise forms.ValidationError(TOO_MANY_LOGINS, code="too_many")
        try:
            data = super().clean()
        except forms.ValidationError:
            if name:
                login_failed(self.request, name)
            raise
        login_worked(name)
        return data


# ---------- robots on public forms ----------

STAMP_SALT = "zen.form-stamp"
MIN_SECONDS = 2


class RobotCheck:
    """Mixed into public forms (before the form class). Templates skip its fields in their loops
    and include partials/robot_check.html inside the <form> instead."""

    robot_error = "That didn't go through. Please wait a moment and send it again."
    ROBOT_FIELDS = ("nickname", "shown")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nickname"] = forms.CharField(required=False, label="Leave this empty", widget=forms.TextInput(attrs={
            "tabindex": "-1", "autocomplete": "off",
        }))
        self.fields["shown"] = forms.CharField(required=False, widget=forms.HiddenInput)
        self.initial["shown"] = signing.dumps(timezone.now().timestamp(), salt=STAMP_SALT)

    def looks_like_a_robot(self):
        data = self.data
        if (data.get("nickname") or "").strip():
            return True
        try:
            shown = signing.loads(data.get("shown") or "", salt=STAMP_SALT, max_age=2 * 24 * 3600)
        except signing.BadSignature:
            return True
        return timezone.now().timestamp() - float(shown) < MIN_SECONDS

    def clean(self):
        data = super().clean()
        if self.is_bound and self.looks_like_a_robot():
            raise forms.ValidationError(self.robot_error, code="robot")
        return data


def human_stamp(seconds_ago=10):
    """For tests: the hidden fields of a public form as a person sends them."""
    return {"nickname": "", "shown": signing.dumps(timezone.now().timestamp() - seconds_ago, salt=STAMP_SALT)}
