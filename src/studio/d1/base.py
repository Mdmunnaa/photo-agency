"""
Cloudflare D1 database backend: django-cf's D1 backend with one fix.

django-cf says D1 supports SELECT ... FOR UPDATE, but D1 is SQLite and doesn't,
so anything that uses select_for_update() (for example update_or_create) fails.
Turning the feature off makes Django skip FOR UPDATE, exactly as it does on SQLite.
"""
from django_cf.db.backends.d1.base import DatabaseWrapper as D1DatabaseWrapper
from django_cf.db.base_engine import CFDatabaseFeatures


class DatabaseFeatures(CFDatabaseFeatures):
    has_select_for_update = False
    has_select_for_update_nowait = False
    has_select_for_update_skip_locked = False
    has_select_for_update_of = False


class DatabaseWrapper(D1DatabaseWrapper):
    features_class = DatabaseFeatures
