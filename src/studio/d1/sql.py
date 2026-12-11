"""Telling reads from writes for D1, quickly.

django-cf parses every query with sqlparse only to learn whether it changes data, which costs a
few milliseconds of CPU per query (more on Workers). The first word of the SQL Django writes
says the same thing, so that is all this looks at.
"""
import re

_FIRST_WORD = re.compile(r"\s*\(*\s*([A-Za-z]+)")
_WRITES = frozenset({"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "REPLACE"})


def is_read_only_query(sql):
    """Same answer as django-cf's sqlparse-based check: anything that isn't a write is a read."""
    match = _FIRST_WORD.match(sql or "")
    if not match:
        return False
    word = match.group(1).upper()
    if word == "WITH":  # a CTE can end in either; Django doesn't write these, but be exact
        return parsed_is_read_only(sql)
    return word not in _WRITES


def parsed_is_read_only(sql):
    """django-cf's original check (django_cf.db.base_engine.is_read_only_query), kept for CTEs
    and for the tests, which compare the two."""
    import sqlparse

    parsed = sqlparse.parse(sql.strip())
    if not parsed:
        return False
    kind = parsed[0].get_type().upper()
    return kind == "SELECT" or kind not in _WRITES
