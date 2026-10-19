# Migrations

Files under `versions/` are immutable once released: CI refuses an edit of an
existing migration. Fix forward with a new one.

`0001_initial_schema` creates the whole schema with explicit operations, so a
migration never depends on today's `db/models.py`. A new migration adds its
own objects the same way, and the PostgreSQL release gate
(`scripts/postgres_release_gate.py`) checks that the migrated schema matches
the models before merge.
