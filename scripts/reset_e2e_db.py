"""Drop and recreate the end-to-end database, then migrate it.

Usage: python scripts/reset_e2e_db.py <database_url>
"""

import subprocess
import sys

from sqlalchemy import create_engine, text

url = sys.argv[1]
base, name = url.rsplit("/", 1)
admin = create_engine(base + "/postgres", isolation_level="AUTOCOMMIT")
with admin.connect() as conn:
    conn.execute(text(f'drop database if exists "{name}" with (force)'))
    conn.execute(text(f'create database "{name}"'))
subprocess.run(
    ["alembic", "upgrade", "head"],
    check=True,
    env={**__import__("os").environ, "DATABASE_URL": url},
)
