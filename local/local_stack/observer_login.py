from __future__ import annotations

from local_stack.database import psql
from local_stack.settings import _as


def observer() -> str:
    """A login that can read tables and activity and nothing else, for `python -m observability sql`."""
    psql(
        "postgres",
        """
        set client_min_messages = warning;
        do $$ begin
          if not exists (select from pg_roles where rolname = 'conclave_observer') then
            create role conclave_observer;
          end if;
        end $$;
        alter role conclave_observer login nosuperuser nocreatedb nocreaterole nobypassrls;
        grant pg_read_all_data, pg_read_all_stats to conclave_observer;
    """,
    )
    return _as("conclave_observer", "").rstrip("/")
