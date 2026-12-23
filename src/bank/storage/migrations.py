"""Applies the SQL files in db/migrations once each, in order."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import psycopg

_LOCK_ID = 7_201_045


@dataclass(frozen=True, slots=True)
class Migration:
    version: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def migrations_folder() -> Path:
    packaged = Path(__file__).parent.parent / "_migrations"
    if packaged.is_dir():
        return packaged
    return Path(__file__).parents[3] / "db" / "migrations"


def load_migrations(folder: Path | None = None) -> list[Migration]:
    files = sorted((folder or migrations_folder()).glob("*.sql"))
    if not files:
        raise RuntimeError("no migration files were found")
    return [Migration(file.stem, file.read_text(encoding="utf-8")) for file in files]


def migrate(url: str, folder: Path | None = None) -> list[str]:
    """Return the versions applied now. Editing an applied file is an error."""
    applied: list[str] = []
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", [_LOCK_ID])
        conn.execute(
            "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
            "version text PRIMARY KEY, checksum char(64) NOT NULL, "
            "applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done: dict[str, str] = dict(
            conn.execute("SELECT version, checksum FROM public.schema_migrations").fetchall()
        )
        for migration in load_migrations(folder):
            if migration.version in done:
                if done[migration.version] != migration.checksum:
                    raise RuntimeError(f"{migration.version} was edited after it was applied")
                continue
            with conn.transaction():
                conn.execute(migration.sql.encode())
                conn.execute(
                    "INSERT INTO public.schema_migrations (version, checksum) VALUES (%s, %s)",
                    [migration.version, migration.checksum],
                )
            applied.append(migration.version)
    return applied
