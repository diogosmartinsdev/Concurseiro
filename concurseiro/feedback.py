import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "sugestoes.sqlite3"


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS suggestions (
                id INTEGER PRIMARY KEY,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def save(path, message):
    with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
        connection.execute(
            "INSERT INTO suggestions(message, created_at) VALUES (?, ?)",
            (message, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )


def delete(path, identifier):
    with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
        result = connection.execute("DELETE FROM suggestions WHERE id=?", (identifier,))
        return result.rowcount > 0


def list_recent(path, limit):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute(
            "SELECT id, message, created_at FROM suggestions ORDER BY id DESC LIMIT ?", (limit,),
        ).fetchall()


def main():
    parser = argparse.ArgumentParser(description="Consultar sugestões do Concurseiro no computador do servidor.")
    parser.add_argument("--limit", type=int, default=50, choices=range(1, 1001), metavar="1–1000")
    args = parser.parse_args()
    if not DEFAULT_DB.exists():
        print("Ainda não há sugestões.")
        return
    results = list_recent(DEFAULT_DB, args.limit)
    if not results:
        print("Ainda não há sugestões.")
    for identifier, message, created_at in results:
        when = datetime.fromisoformat(created_at).astimezone().strftime("%d/%m/%Y %H:%M")
        print(f"#{identifier} · {when}")
        print(message)
        print()


if __name__ == "__main__":
    main()
