from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


DATABASE_PATH = Path(__file__).with_name("scheduler.db")


def connect():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with closing(connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS linkedin_accounts (
                id INTEGER PRIMARY KEY,
                linkedin_member_id TEXT NOT NULL UNIQUE,
                encrypted_access_token BLOB NOT NULL,
                token_expires_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY,
                linkedin_account_id INTEGER NOT NULL REFERENCES linkedin_accounts(id),
                content TEXT NOT NULL,
                scheduled_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK (status IN ('scheduled', 'processing', 'published', 'failed')),
                retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
                next_retry_at TEXT,
                error_message TEXT,
                request_id TEXT NOT NULL UNIQUE CHECK (length(trim(request_id)) > 0),
                linkedin_post_id TEXT,
                needs_manual_verification INTEGER NOT NULL DEFAULT 0
                    CHECK (needs_manual_verification IN (0, 1))
            )
        """)
        columns = connection.execute("PRAGMA table_info(posts)").fetchall()
        if not any(column["name"] == "needs_manual_verification" for column in columns):
            connection.execute("""
                ALTER TABLE posts ADD COLUMN needs_manual_verification
                INTEGER NOT NULL DEFAULT 0 CHECK (needs_manual_verification IN (0, 1))
            """)
            connection.execute("""
                UPDATE posts
                SET needs_manual_verification = 1
                WHERE (status = 'published' AND linkedin_post_id IS NULL)
                   OR (status = 'failed' AND error_message LIKE '%Publishing is unconfirmed.')
            """)


        columns = connection.execute("PRAGMA table_info(posts)").fetchall()
        if not any(column["name"] == "post_type" for column in columns):
            schema = connection.execute("SELECT sql FROM sqlite_master WHERE name = 'posts'").fetchone()[0]
            schema = schema.replace("CREATE TABLE posts", "CREATE TABLE new_posts", 1)
            schema = schema.replace("scheduled_at TEXT NOT NULL", "scheduled_at TEXT")
            schema = schema.replace("'published', 'failed'", "'published', 'failed', 'draft', 'cancelled'")
            schema = schema.rsplit(")", 1)[0] + """,
                post_type TEXT NOT NULL DEFAULT 'text',
                created_at TEXT,
                updated_at TEXT
            )"""
            connection.execute(schema)
            names = ", ".join(column["name"] for column in columns)
            connection.execute(f"INSERT INTO new_posts ({names}) SELECT {names} FROM posts")
            connection.execute("DROP TABLE posts")
            connection.execute("ALTER TABLE new_posts RENAME TO posts")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES linkedin_accounts(id),
                expires_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS attachments (
                id INTEGER PRIMARY KEY,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE,
                media_type TEXT NOT NULL,
                size INTEGER NOT NULL,
                asset_urn TEXT
            )
        """)
        columns = connection.execute("PRAGMA table_info(posts)").fetchall()
        if not any(column["name"] == "details" for column in columns):
            connection.execute("ALTER TABLE posts ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
        connection.execute("CREATE INDEX IF NOT EXISTS posts_due ON posts(status, scheduled_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS attachments_post ON attachments(post_id)")


def to_utc_text(timestamp: datetime) -> str:
    if timestamp.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone.")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


def save_linkedin_account(
    linkedin_member_id: str, encrypted_access_token: bytes, token_expires_at: datetime
) -> int:
    with closing(connect()) as connection, connection:
        account = connection.execute(
            """
            INSERT INTO linkedin_accounts
                (linkedin_member_id, encrypted_access_token, token_expires_at)
            VALUES (?, ?, ?)
            ON CONFLICT (linkedin_member_id) DO UPDATE SET
                encrypted_access_token = excluded.encrypted_access_token,
                token_expires_at = excluded.token_expires_at
            RETURNING id
            """,
            (linkedin_member_id, encrypted_access_token, to_utc_text(token_expires_at)),
        ).fetchone()
        return account["id"]


def list_linkedin_accounts(account_id):
    with closing(connect()) as connection:
        rows = connection.execute(
            "SELECT id, linkedin_member_id, token_expires_at FROM linkedin_accounts WHERE id = ?", (account_id,)
        ).fetchall()
        return [dict(row) for row in rows]


def create_post(
    linkedin_account_id: int, content: str, scheduled_at: datetime, request_id: str
) -> int:
    now = to_utc_text(datetime.now(timezone.utc))
    with closing(connect()) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO posts (linkedin_account_id, content, scheduled_at, request_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (linkedin_account_id, content, to_utc_text(scheduled_at), request_id, now, now),
        )
        return cursor.lastrowid


def get_post_by_request_id(request_id: str):
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT * FROM posts WHERE request_id = ?", (request_id,)
        ).fetchone()
        if row is None:
            return None
        return dict(row)


def list_posts():
    with closing(connect()) as connection:
        rows = connection.execute("SELECT * FROM posts ORDER BY scheduled_at, id").fetchall()
        return [dict(row) for row in rows]


if __name__ == "__main__":
    initialize_database()
    print(f"Database initialized at {DATABASE_PATH}")
