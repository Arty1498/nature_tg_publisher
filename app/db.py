import os
import sqlite3
from datetime import datetime
from typing import List, Optional, Dict, Any

from app.config import get_config


def get_connection() -> sqlite3.Connection:
    config = get_config()
    os.makedirs(os.path.dirname(config.database_path), exist_ok=True)

    conn = sqlite3.connect(config.database_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            run_date TEXT NOT NULL,
            external_id TEXT NOT NULL UNIQUE,

            source_username TEXT NOT NULL,
            source_url TEXT,
            ig_published_at TEXT,

            original_caption TEXT NOT NULL,
            ru_text TEXT,
            image_prompt TEXT,
            image_path TEXT,

            status TEXT NOT NULL,
            slot_index INTEGER,
            slot_time TEXT,

            admin_message_id INTEGER,
            admin_sent_at TEXT,

            published_at TEXT,
            error TEXT,

            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_posts_run_date
        ON posts(run_date)
        """
    )

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_posts_status
        ON posts(status)
        """
    )

    _ensure_column(cur, "posts", "publish_date", "TEXT")
    _ensure_column(cur, "posts", "article_source_url", "TEXT")
    _ensure_column(cur, "posts", "ig_like_count", "INTEGER")
    _ensure_column(cur, "posts", "media_kind", "TEXT")

    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_posts_publish_date
        ON posts(publish_date)
        """
    )

    conn.commit()
    conn.close()


def _ensure_column(cur: sqlite3.Cursor, table: str, column: str, col_type: str) -> None:
    cur.execute(f"PRAGMA table_info({table})")
    columns = {row[1] for row in cur.fetchall()}
    if column not in columns:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def now_iso() -> str:
    return datetime.utcnow().isoformat()


def insert_post(
    run_date: str,
    publish_date: str,
    external_id: str,
    source_username: str,
    source_url: str,
    ig_published_at: str,
    original_caption: str,
    ru_text: str,
    image_prompt: str,
    image_path: Optional[str],
    media_kind: str = "photo",
    ig_like_count: int = 0,
    slot_index: Optional[int] = None,
    slot_time: Optional[str] = None,
    article_source_url: Optional[str] = None,
) -> bool:
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute(
            """
            INSERT INTO posts (
                run_date, publish_date, external_id, source_username, source_url, ig_published_at,
                original_caption, ru_text, image_prompt, image_path, media_kind,
                status, slot_index, slot_time, article_source_url, ig_like_count,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_date,
                publish_date,
                external_id,
                source_username,
                source_url,
                ig_published_at,
                original_caption,
                ru_text,
                image_prompt,
                image_path,
                media_kind,
                "generated",
                slot_index,
                slot_time,
                article_source_url,
                ig_like_count,
                now_iso(),
                now_iso(),
            ),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def update_post(post_id: int, **fields: Any) -> None:
    if not fields:
        return

    fields["updated_at"] = now_iso()

    keys = list(fields.keys())
    values = [fields[k] for k in keys]

    set_clause = ", ".join([f"{k}=?" for k in keys])

    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        f"UPDATE posts SET {set_clause} WHERE id=?",
        values + [post_id],
    )

    conn.commit()
    conn.close()


def get_post_by_id(post_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT * FROM posts WHERE id=?", (post_id,))
    row = cur.fetchone()

    conn.close()

    return dict(row) if row else None


def get_post_by_external_id(external_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT * FROM posts WHERE external_id=?", (external_id,))
    row = cur.fetchone()

    conn.close()

    return dict(row) if row else None


def list_posts_for_date(run_date: str) -> List[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM posts
        WHERE run_date=?
        ORDER BY slot_index ASC, id ASC
        """,
        (run_date,),
    )

    rows = cur.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def list_unsent_generated_posts(run_date: str) -> List[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM posts
        WHERE run_date=?
          AND status='generated'
          AND admin_message_id IS NULL
        ORDER BY COALESCE(ig_like_count, 0) DESC, id ASC
        """,
        (run_date,),
    )

    rows = cur.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def get_approved_post_by_likes_rank(rank: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM posts
        WHERE status='approved'
          AND published_at IS NULL
        ORDER BY COALESCE(ig_like_count, 0) DESC, id ASC
        LIMIT 1 OFFSET ?
        """,
        (rank,),
    )

    row = cur.fetchone()
    conn.close()

    return dict(row) if row else None


def count_approved_unpublished() -> int:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT COUNT(*) FROM posts
        WHERE status='approved'
          AND published_at IS NULL
        """
    )

    count = cur.fetchone()[0]
    conn.close()
    return int(count)


def count_published_on_date(day: str) -> int:
    import pytz

    config = get_config()
    tz = pytz.timezone(config.timezone)

    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT published_at FROM posts
        WHERE status='published'
          AND published_at IS NOT NULL
        """
    )

    count = 0
    for (published_at,) in cur.fetchall():
        if not published_at:
            continue
        try:
            dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = pytz.utc.localize(dt)
        if dt.astimezone(tz).strftime("%Y-%m-%d") == day:
            count += 1

    conn.close()
    return count


def list_posts_for_publish_date(publish_date: str) -> List[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM posts
        WHERE COALESCE(publish_date, run_date)=?
        ORDER BY COALESCE(ig_like_count, 0) DESC, id ASC
        """,
        (publish_date,),
    )

    rows = cur.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def get_post_for_slot(publish_date: str, slot_index: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM posts
        WHERE COALESCE(publish_date, run_date)=?
          AND slot_index=?
        ORDER BY id ASC
        LIMIT 1
        """,
        (publish_date, slot_index),
    )

    row = cur.fetchone()
    conn.close()

    return dict(row) if row else None


def backfill_publish_dates(prepare_time: str, timezone: str) -> int:
    from app.schedule import compute_publish_date

    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, run_date, slot_time, publish_date
        FROM posts
        WHERE publish_date IS NULL OR publish_date=''
        """
    )
    rows = cur.fetchall()
    updated = 0

    for row in rows:
        publish_date = compute_publish_date(
            run_date=row["run_date"],
            slot_time=row["slot_time"] or "00:00",
            prepare_time=prepare_time,
            timezone=timezone,
        )
        cur.execute(
            "UPDATE posts SET publish_date=?, updated_at=? WHERE id=?",
            (publish_date, now_iso(), row["id"]),
        )
        updated += 1

    conn.commit()
    conn.close()
    return updated


def delete_post(post_id: int) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM posts WHERE id=?", (post_id,))
    conn.commit()
    conn.close()


def reset_post_for_resend(post_id: int) -> None:
    update_post(
        post_id,
        status="generated",
        admin_message_id=None,
        admin_sent_at=None,
        error=None,
    )


def external_id_exists(external_id: str) -> bool:
    return get_post_by_external_id(external_id) is not None