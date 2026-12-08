from django.conf import settings

from .models import Service

# The 24 patches of a standard photographic color chart, used as the brand motif.
COLOR_CHART = [
    "#735244", "#C29682", "#627A9D", "#576C43", "#8580B1", "#67BDAA",
    "#D67E2C", "#505BA6", "#C15A63", "#5E3C6C", "#9DBC40", "#E0A32E",
    "#383D96", "#469449", "#AF363C", "#E7C71F", "#BB5695", "#0885A1",
    "#F3F3F2", "#C8C8C8", "#A0A0A0", "#7A7A79", "#555555", "#343434",
]


def studio(request):
    return {
        "STUDIO": settings.STUDIO,
        "COLOR_CHART": COLOR_CHART,
        "nav_services": Service.objects.filter(is_active=True).only("title", "slug", "color"),
    }
