"""Sign in with Google (OAuth 2.0 authorization code flow, OpenID Connect)."""
import base64
import json
import logging
import secrets
import time
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.crypto import constant_time_compare

from studio.http import post_form

from .models import ClientProfile

log = logging.getLogger(__name__)
User = get_user_model()

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")


def enabled():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def redirect_uri(request):
    url = request.build_absolute_uri(reverse("portal:google_callback"))
    if settings.ON_CLOUDFLARE and url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url


def start(request):
    if not enabled():
        raise Http404
    from .views import safe_next

    state = secrets.token_urlsafe(24)
    request.session["google_state"] = state
    request.session["google_next"] = safe_next(request, "")
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return redirect(f"{AUTH_URL}?{urlencode(params)}")


def decode_id_token(token):
    """Read the claims in a Google ID token received directly from Google's token endpoint over HTTPS."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def valid_claims(claims):
    return (
        claims.get("iss") in ISSUERS
        and claims.get("aud") == settings.GOOGLE_CLIENT_ID
        and int(claims.get("exp", 0)) > time.time()
        and claims.get("email_verified") in (True, "true")
        and claims.get("sub")
        and claims.get("email")
    )


def user_for(claims):
    from hq.models import Contact

    sub = str(claims["sub"])
    email = claims["email"].strip().lower()
    profile = ClientProfile.objects.filter(google_sub=sub).select_related("user").first()
    if profile:
        return profile.user
    # Google has verified this email address, so it's safe to link an existing account.
    user = User.objects.filter(username=email).first() or User.objects.filter(email__iexact=email).first()
    if user is None:
        user = User.objects.create_user(
            username=email, email=email,
            first_name=(claims.get("given_name") or "")[:150], last_name=(claims.get("family_name") or "")[:150],
        )
        Contact.remember(email, name=claims.get("name") or "", source=Contact.Source.SIGNUP)
    profile, _ = ClientProfile.objects.get_or_create(user=user)
    profile.google_sub = sub
    profile.save(update_fields=["google_sub"])
    return user


def callback(request):
    if not enabled():
        raise Http404
    expected = request.session.pop("google_state", "")
    next_url = request.session.pop("google_next", "")
    if request.GET.get("error"):
        messages.info(request, "Google sign-in was cancelled.")
        return redirect("portal:login")
    if not expected or not constant_time_compare(expected, request.GET.get("state", "")) or not request.GET.get("code"):
        messages.error(request, "That sign-in link has expired. Please try again.")
        return redirect("portal:login")
    try:
        tokens = post_form(TOKEN_URL, {
            "code": request.GET["code"],
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri(request),
            "grant_type": "authorization_code",
        })
    except Exception:
        log.exception("Google token exchange failed")
        messages.error(request, "We couldn't reach Google. Please try again, or log in with your email.")
        return redirect("portal:login")
    claims = decode_id_token(tokens.get("id_token", ""))
    if not valid_claims(claims):
        messages.error(request, "Google didn't confirm your email address. Please try again, or log in with your email.")
        return redirect("portal:login")
    user = user_for(claims)
    if not user.is_active:
        messages.error(request, "This account is switched off. Email us if you think that's a mistake.")
        return redirect("portal:login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect(next_url or (reverse("hq:home") if user.is_staff else reverse("portal:home")))
