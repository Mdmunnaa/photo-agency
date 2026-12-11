"""
Cloudflare D1 database backend: django-cf's D1 backend with two fixes.

1. django-cf says D1 supports SELECT ... FOR UPDATE, but D1 is SQLite and doesn't,
   so anything that uses select_for_update() (for example update_or_create) fails.
   Turning the feature off makes Django skip FOR UPDATE, exactly as it does on SQLite.
2. django-cf parses every query with sqlparse to see whether it's a read; that costs several
   milliseconds of CPU per query on Workers. studio.d1.sql answers from the first word instead.
"""
from django_cf.db.backends.d1.base import DatabaseWrapper as D1DatabaseWrapper
from django_cf.db.base_engine import CFDatabaseFeatures, CFResult

from .sql import is_read_only_query


class DatabaseFeatures(CFDatabaseFeatures):
    has_select_for_update = False
    has_select_for_update_nowait = False
    has_select_for_update_skip_locked = False
    has_select_for_update_of = False


class DatabaseWrapper(D1DatabaseWrapper):
    features_class = DatabaseFeatures

    def run_query(self, query, params=None) -> CFResult:
        # Same as django-cf's run_query, with the quick read/write check.
        from pyodide.ffi import run_sync
        from workers import env

        proc_query, params = self.process_query(query, params)
        db = getattr(env, self.binding)
        stmt = db.prepare(proc_query).bind(*params) if params else db.prepare(proc_query)

        if is_read_only_query(proc_query):
            response = run_sync(stmt.raw())
            return CFResult.from_object(query, params, response, len(response), 0)

        response = run_sync(stmt.all())
        meta = response["meta"]
        return CFResult.from_object(
            query, params, response["results"], meta["rows_read"], meta["rows_written"], meta["last_row_id"]
        )
