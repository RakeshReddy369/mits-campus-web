#!/usr/bin/env python3
"""
MITS CAMPUS WEB - Login & Usage Analytics Database
Stores login and usage analytics permanently in PostgreSQL (via DATABASE_URL)
when configured, with automatic local SQLite (usage_stats.db) fallback.
Never stores passwords.
"""

import os
import ssl
import hmac
import html
import time
import queue
import hashlib
import sqlite3
import threading
import urllib.parse
from datetime import datetime, timezone, timedelta

try:
    import pg8000.dbapi as pg8000_dbapi
except ImportError:
    pg8000_dbapi = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IST_OFFSET = timezone(timedelta(hours=5, minutes=30))
_DB_LOCK = threading.Lock()
_PG_LOCK = threading.Lock()
_PG_CONN = None
_LAST_CLOUD_ERROR = None
_SCHEMA_READY_SQLITE = False
_SCHEMA_READY_PG = False
_STATS_CACHE = None
_STATS_CACHE_TTL = 15.0
_LOG_QUEUE = queue.Queue(maxsize=1000)
_WORKER_LOCK = threading.Lock()
_WORKER_STARTED = False


def _load_dotenv():
    """Loads key=value pairs from local .env file if present without overriding env."""
    env_path = os.path.join(SCRIPT_DIR, ".env")
    if not os.path.exists(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k:
                    os.environ.setdefault(k, v)
    except OSError:
        pass


_load_dotenv()


def _get_db_path():
    """Returns writable SQLite file path (project dir locally, /tmp if read-only)."""
    candidate = os.path.join(SCRIPT_DIR, "usage_stats.db")
    try:
        os.makedirs(SCRIPT_DIR, exist_ok=True)
        with open(candidate, "a", encoding="utf-8"):
            pass
        return candidate
    except OSError:
        return "/tmp/usage_stats.db"


DB_PATH = _get_db_path()


def _get_database_url():
    """Returns configured PostgreSQL connection URL if set, else None."""
    for env_name in ("DATABASE_URL", "POSTGRES_URL"):
        val = (os.environ.get(env_name) or "").strip().strip('"').strip("'")
        if val:
            return val
    return None


def _connect_postgres(db_url):
    """Connects to PostgreSQL using pure-Python pg8000 driver."""
    if pg8000_dbapi is None:
        raise RuntimeError("pg8000 package is not installed")

    parsed = urllib.parse.urlparse(db_url)
    query = urllib.parse.parse_qs(parsed.query)
    sslmode = (query.get("sslmode", [""])[0] or "").lower()
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    database = (parsed.path or "").lstrip("/") or "postgres"
    user = urllib.parse.unquote(parsed.username or "")
    password = urllib.parse.unquote(parsed.password or "")

    use_ssl = sslmode != "disable" and host not in ("localhost", "127.0.0.1")
    ssl_ctx = ssl.create_default_context() if use_ssl else None

    return pg8000_dbapi.connect(
        user=user,
        password=password,
        host=host,
        port=port,
        database=database,
        ssl_context=ssl_ctx,
        timeout=8,
    )


def _get_pg_conn(db_url):
    """Returns a persistent PostgreSQL connection (caller must hold _PG_LOCK)."""
    global _PG_CONN
    if _PG_CONN is not None:
        return _PG_CONN
    _PG_CONN = _connect_postgres(db_url)
    return _PG_CONN


def _reset_pg_conn():
    """Closes and clears the cached PostgreSQL connection (caller must hold _PG_LOCK)."""
    global _PG_CONN
    if _PG_CONN is not None:
        try:
            _PG_CONN.close()
        except Exception:
            pass
        _PG_CONN = None


def get_admin_user():
    """Returns configured admin username for /admin login."""
    return (os.environ.get("ADMIN_USER") or "admin").strip() or "admin"


def get_admin_key():
    """Returns configured admin access key / password for /admin and /api/stats."""
    val = (
        os.environ.get("ADMIN_KEY")
        or os.environ.get("ADMIN_PASS")
        or os.environ.get("ADMIN_PASSWORD")
        or os.environ.get("admin")
        or "mits-admin-2026"
    )
    return val.strip() or "mits-admin-2026"


def is_authorized(provided_key):
    """Constant-time validation for the admin key."""
    expected = get_admin_key()
    if not provided_key or not expected:
        return False
    return hmac.compare_digest(str(provided_key).strip(), str(expected))


def verify_admin_credentials(username, password):
    """Validates admin username and password/key in constant time."""
    expected_user = get_admin_user()
    expected_key = get_admin_key()
    if not username or not password or not expected_user or not expected_key:
        return False
    user_ok = hmac.compare_digest(str(username).strip().lower(), expected_user.lower())
    pass_ok = hmac.compare_digest(str(password).strip(), expected_key)
    return user_ok and pass_ok


def _sign_payload(expires_ts):
    secret = f"mits_admin_session_v1:{get_admin_key()}".encode("utf-8")
    msg = str(expires_ts).encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def create_session_token(ttl_seconds=86400):
    """Creates a signed expiring session token for the admin cookie."""
    expires = int(time.time()) + ttl_seconds
    sig = _sign_payload(expires)
    return f"{expires}.{sig}"


def verify_session_token(token):
    """Verifies the signed admin session cookie token."""
    if not token or "." not in str(token):
        return False
    try:
        exp_str, sig = str(token).split(".", 1)
        expires = int(exp_str)
        if expires < int(time.time()):
            return False
        expected_sig = _sign_payload(expires)
        return hmac.compare_digest(sig, expected_sig)
    except Exception:
        return False


def _exec_sql(conn, sql, params=(), is_pg=False):
    """Executes SQL across SQLite (?) and pg8000 (%s) uniformly."""
    if is_pg:
        sql = sql.replace("?", "%s")
    cur = conn.cursor()
    cur.execute(sql, tuple(params))
    return cur


def _ensure_schema(conn, is_pg=False):
    global _SCHEMA_READY_SQLITE, _SCHEMA_READY_PG
    if is_pg and _SCHEMA_READY_PG:
        return
    if not is_pg and _SCHEMA_READY_SQLITE:
        return

    id_col = "BIGSERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    _exec_sql(
        conn,
        f"""
        CREATE TABLE IF NOT EXISTS login_logs (
            id {id_col},
            event_type TEXT NOT NULL,
            username TEXT DEFAULT '',
            student_name TEXT DEFAULT '',
            overall_pct DOUBLE PRECISION,
            user_agent TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        is_pg=is_pg,
    )
    _exec_sql(
        conn,
        """
        CREATE TABLE IF NOT EXISTS students (
            username TEXT PRIMARY KEY,
            student_name TEXT DEFAULT '',
            login_count INTEGER NOT NULL DEFAULT 1,
            last_pct DOUBLE PRECISION,
            last_device TEXT DEFAULT '',
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        )
        """,
        is_pg=is_pg,
    )
    _exec_sql(
        conn,
        "CREATE INDEX IF NOT EXISTS idx_login_logs_event ON login_logs(event_type)",
        is_pg=is_pg,
    )
    _exec_sql(
        conn,
        "CREATE INDEX IF NOT EXISTS idx_login_logs_created ON login_logs(created_at)",
        is_pg=is_pg,
    )
    _exec_sql(
        conn,
        "CREATE INDEX IF NOT EXISTS idx_students_last_seen ON students(last_seen_at)",
        is_pg=is_pg,
    )

    # Backfill permanent students table once from existing login_logs if empty
    count_cur = _exec_sql(conn, "SELECT COUNT(*) FROM students", is_pg=is_pg)
    if (count_cur.fetchone() or [0])[0] == 0:
        rows_cur = _exec_sql(
            conn,
            """
            SELECT username, student_name, overall_pct, user_agent, created_at
            FROM login_logs
            WHERE event_type = 'login_success' AND username != ''
            ORDER BY id ASC
            """,
            is_pg=is_pg,
        )
        for uname, sname, pct, ua, created_at in rows_cur.fetchall():
            _upsert_student(
                conn,
                {
                    "username": str(uname).strip().upper(),
                    "student_name": str(sname or "").strip(),
                    "overall_pct": pct,
                    "user_agent": str(ua or ""),
                    "created_at": str(created_at or ""),
                },
                is_pg=is_pg,
            )

    conn.commit()
    if is_pg:
        _SCHEMA_READY_PG = True
    else:
        _SCHEMA_READY_SQLITE = True


def _upsert_student(conn, payload, is_pg=False):
    uname = payload.get("username") or ""
    if not uname:
        return
    sname = payload.get("student_name") or ""
    pct = payload.get("overall_pct")
    device = _short_device(payload.get("user_agent") or "")
    ts = payload.get("created_at") or datetime.now(timezone.utc).isoformat()

    _exec_sql(
        conn,
        """
        INSERT INTO students
            (username, student_name, login_count, last_pct, last_device, first_seen_at, last_seen_at)
        VALUES (?, ?, 1, ?, ?, ?, ?)
        ON CONFLICT (username) DO UPDATE SET
            student_name = CASE
                WHEN excluded.student_name != '' THEN excluded.student_name
                ELSE students.student_name
            END,
            login_count = students.login_count + 1,
            last_pct = COALESCE(excluded.last_pct, students.last_pct),
            last_device = excluded.last_device,
            last_seen_at = excluded.last_seen_at
        """,
        (uname, sname, pct, device, ts, ts),
        is_pg=is_pg,
    )


def _record_event_conn(conn, payload, is_pg=False):
    _ensure_schema(conn, is_pg=is_pg)
    _exec_sql(
        conn,
        """
        INSERT INTO login_logs
            (event_type, username, student_name, overall_pct, user_agent, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            payload["event_type"],
            payload["username"],
            payload["student_name"],
            payload["overall_pct"],
            payload["user_agent"],
            payload["created_at"],
        ),
        is_pg=is_pg,
    )
    if payload["event_type"] == "login_success" and payload["username"]:
        _upsert_student(conn, payload, is_pg=is_pg)
    conn.commit()
    if is_pg:
        _SCHEMA_READY_PG = True
    else:
        _SCHEMA_READY_SQLITE = True


def _persist_event(payload):
    global _LAST_CLOUD_ERROR, _STATS_CACHE
    _STATS_CACHE = None
    with _DB_LOCK:
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            _record_event_conn(conn, payload, is_pg=False)
            conn.close()
        except Exception:
            pass

    db_url = _get_database_url()
    if db_url:
        with _PG_LOCK:
            for attempt in range(2):
                try:
                    pg_conn = _get_pg_conn(db_url)
                    _record_event_conn(pg_conn, payload, is_pg=True)
                    _LAST_CLOUD_ERROR = None
                    break
                except Exception as exc:
                    _reset_pg_conn()
                    if attempt == 1:
                        _LAST_CLOUD_ERROR = f"PostgreSQL write error: {exc}"


def _log_worker_loop():
    while True:
        payload = _LOG_QUEUE.get()
        try:
            _persist_event(payload)
        except Exception:
            pass
        finally:
            _LOG_QUEUE.task_done()


def _ensure_log_worker():
    global _WORKER_STARTED
    if _WORKER_STARTED:
        return
    with _WORKER_LOCK:
        if not _WORKER_STARTED:
            t = threading.Thread(target=_log_worker_loop, daemon=True, name="analytics-log-worker")
            t.start()
            _WORKER_STARTED = True


def log_event(
    event_type,
    username="",
    student_name="",
    overall_pct=None,
    user_agent="",
):
    """Records a usage/login event permanently to Postgres (if configured) and local SQLite."""
    payload = {
        "event_type": str(event_type)[:32],
        "username": str(username or "").strip().upper()[:32],
        "student_name": str(student_name or "").strip()[:120],
        "overall_pct": round(float(overall_pct), 2)
        if overall_pct is not None
        else None,
        "user_agent": str(user_agent or "").strip()[:200],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    if os.environ.get("VERCEL"):
        _persist_event(payload)
        return

    _ensure_log_worker()
    try:
        _LOG_QUEUE.put_nowait(payload)
    except queue.Full:
        pass


def _format_ist(iso_str):
    try:
        clean = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_OFFSET).strftime("%d %b %Y, %I:%M %p")
    except Exception:
        return str(iso_str or "")


def _ist_date_str(iso_str):
    try:
        clean = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_OFFSET).strftime("%Y-%m-%d")
    except Exception:
        return ""


def _summarize_rows(rows, storage_name, limit=50, warning=None):
    today_ist = datetime.now(IST_OFFSET).strftime("%Y-%m-%d")

    total_visits = 0
    total_logins = 0
    failed_logins = 0
    demo_uses = 0
    today_logins = 0
    recent_logins = []
    students_map = {}

    for row in rows:
        ev = row.get("event_type", "")
        uname = (row.get("username") or "").strip().upper()
        sname = (row.get("student_name") or "").strip()
        pct = row.get("overall_pct")
        ua = row.get("user_agent") or ""
        created = row.get("created_at") or ""

        if ev == "visit":
            total_visits += 1
        elif ev == "demo":
            demo_uses += 1
        elif ev == "login_failed":
            failed_logins += 1
            if len(recent_logins) < limit:
                recent_logins.append(
                    {
                        "event": "failed",
                        "username": uname or "-",
                        "name": sname or "-",
                        "overallPct": pct,
                        "device": _short_device(ua),
                        "timeIST": _format_ist(created),
                    }
                )
        elif ev == "login_success":
            total_logins += 1
            if _ist_date_str(created) == today_ist:
                today_logins += 1

            if uname:
                if uname not in students_map:
                    students_map[uname] = {
                        "username": uname,
                        "name": sname or "-",
                        "loginCount": 1,
                        "lastPct": pct,
                        "lastSeenIST": _format_ist(created),
                    }
                else:
                    students_map[uname]["loginCount"] += 1
                    if sname and students_map[uname]["name"] == "-":
                        students_map[uname]["name"] = sname
                    if students_map[uname]["lastPct"] is None and pct is not None:
                        students_map[uname]["lastPct"] = pct

            if len(recent_logins) < limit:
                recent_logins.append(
                    {
                        "event": "success",
                        "username": uname or "-",
                        "name": sname or "-",
                        "overallPct": pct,
                        "device": _short_device(ua),
                        "timeIST": _format_ist(created),
                    }
                )

    students_list = list(students_map.values())
    students_list.sort(key=lambda s: s["loginCount"], reverse=True)

    return {
        "success": True,
        "storage": storage_name,
        "warning": warning,
        "summary": {
            "totalVisits": total_visits,
            "totalLogins": total_logins,
            "uniqueStudents": len(students_map),
            "todayLogins": today_logins,
            "demoUses": demo_uses,
            "failedLogins": failed_logins,
        },
        "students": students_list[:limit],
        "recentLogins": recent_logins,
        "generatedAtIST": datetime.now(IST_OFFSET).strftime("%d %b %Y, %I:%M:%S %p"),
    }


def _short_device(ua):
    low = (ua or "").lower()
    if "iphone" in low or "ipad" in low:
        return "iPhone / iOS"
    if "android" in low:
        return "Android"
    if "windows" in low:
        return "Windows PC"
    if "macintosh" in low or "mac os" in low:
        return "Mac"
    if "linux" in low:
        return "Linux"
    return "Other"


def _fetch_stats_from_conn(conn, storage_name, limit=50, warning=None, is_pg=False):
    _ensure_schema(conn, is_pg=is_pg)

    counts_cur = _exec_sql(
        conn,
        "SELECT event_type, COUNT(*) FROM login_logs GROUP BY event_type",
        is_pg=is_pg,
    )
    counts = {ev: int(cnt) for ev, cnt in counts_cur.fetchall()}

    today_start_utc = (
        datetime.now(IST_OFFSET)
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .astimezone(timezone.utc)
        .isoformat()
    )
    today_cur = _exec_sql(
        conn,
        "SELECT COUNT(*) FROM login_logs WHERE event_type = 'login_success' AND created_at >= ?",
        (today_start_utc,),
        is_pg=is_pg,
    )
    today_logins = int((today_cur.fetchone() or [0])[0] or 0)

    students_cur = _exec_sql(
        conn,
        """
        SELECT username, student_name, login_count, last_pct, last_device, first_seen_at, last_seen_at
        FROM students
        ORDER BY last_seen_at DESC
        LIMIT 5000
        """,
        is_pg=is_pg,
    )
    students_list = [
        {
            "username": uname,
            "name": sname or "-",
            "loginCount": int(lcount or 1),
            "lastPct": pct,
            "device": device or "-",
            "firstSeenIST": _format_ist(first_seen),
            "lastSeenIST": _format_ist(last_seen),
        }
        for uname, sname, lcount, pct, device, first_seen, last_seen in students_cur.fetchall()
    ]

    recent_cur = _exec_sql(
        conn,
        """
        SELECT event_type, username, student_name, overall_pct, user_agent, created_at
        FROM login_logs
        WHERE event_type IN ('login_success', 'login_failed')
        ORDER BY id DESC
        LIMIT ?
        """,
        (int(limit),),
        is_pg=is_pg,
    )
    recent_logins = [
        {
            "event": "success" if ev == "login_success" else "failed",
            "username": (uname or "").strip().upper() or "-",
            "name": (sname or "").strip() or "-",
            "overallPct": pct,
            "device": _short_device(ua),
            "timeIST": _format_ist(created_at),
        }
        for ev, uname, sname, pct, ua, created_at in recent_cur.fetchall()
    ]

    return {
        "success": True,
        "storage": storage_name,
        "warning": warning,
        "summary": {
            "totalVisits": counts.get("visit", 0),
            "totalLogins": counts.get("login_success", 0),
            "uniqueStudents": len(students_list),
            "todayLogins": today_logins,
            "demoUses": counts.get("demo", 0),
            "failedLogins": counts.get("login_failed", 0),
        },
        "students": students_list,
        "recentLogins": recent_logins,
        "generatedAtIST": datetime.now(IST_OFFSET).strftime("%d %b %Y, %I:%M:%S %p"),
    }


def get_stats(limit=50, force_refresh=False):
    """Fetches permanent student records and usage metrics from Postgres or SQLite."""
    global _STATS_CACHE
    now = time.monotonic()
    cached = _STATS_CACHE
    if (
        not force_refresh
        and cached is not None
        and cached[0] == limit
        and (now - cached[1]) < _STATS_CACHE_TTL
    ):
        return cached[2]

    warning = _LAST_CLOUD_ERROR
    db_url = _get_database_url()

    if db_url:
        with _PG_LOCK:
            for attempt in range(2):
                try:
                    pg_conn = _get_pg_conn(db_url)
                    res = _fetch_stats_from_conn(
                        pg_conn, "postgres", limit=limit, warning=warning, is_pg=True
                    )
                    _STATS_CACHE = (limit, time.monotonic(), res)
                    return res
                except Exception as exc:
                    _reset_pg_conn()
                    if attempt == 1:
                        warning = f"PostgreSQL query error ({exc}); showing local SQLite fallback."

    with _DB_LOCK:
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            try:
                res = _fetch_stats_from_conn(
                    conn, "sqlite", limit=limit, warning=warning, is_pg=False
                )
                _STATS_CACHE = (limit, time.monotonic(), res)
                return res
            finally:
                conn.close()
        except Exception as exc:
            return _summarize_rows([], "sqlite", limit=limit, warning=f"SQLite read error: {exc}")


def warm_up_async():
    """Pre-warms database connection, schema, and stats cache in background."""
    def _warm():
        try:
            get_stats()
        except Exception:
            pass

    threading.Thread(target=_warm, daemon=True, name="analytics-warmup").start()


def render_admin_login_html(error_msg=""):
    """Renders a sleek admin login page for /admin."""
    err_html = (
        f'<div class="err-box">❌ {html.escape(error_msg)}</div>'
        if error_msg
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>MITS CAMPUS WEB — Admin Login</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
      background: #0d0f14;
      color: #f3f4f6;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 100vh;
      padding: 1rem;
    }}
    .card {{
      width: 100%;
      max-width: 390px;
      background: #161922;
      border: 1px solid #262a36;
      border-radius: 16px;
      padding: 1.75rem;
      box-shadow: 0 20px 50px rgba(0,0,0,0.55);
    }}
    .badge {{
      display: inline-block;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: #93c5fd;
      background: rgba(37, 99, 235, 0.14);
      border: 1px solid rgba(37, 99, 235, 0.35);
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      margin-bottom: 0.75rem;
    }}
    h2 {{ font-size: 1.3rem; margin-bottom: 0.35rem; }}
    p.sub {{ color: #9ca3af; font-size: 0.85rem; margin-bottom: 1.25rem; }}
    label {{ display: block; font-size: 0.8rem; color: #d1d5db; font-weight: 600; margin-top: 0.85rem; }}
    input {{
      width: 100%;
      padding: 0.68rem 0.85rem;
      margin-top: 0.35rem;
      border-radius: 9px;
      border: 1px solid #323746;
      background: #0d0f14;
      color: #fff;
      font-size: 0.92rem;
      outline: none;
    }}
    input:focus {{ border-color: #3b82f6; }}
    button {{
      width: 100%;
      margin-top: 1.25rem;
      padding: 0.75rem;
      border-radius: 9px;
      border: none;
      background: linear-gradient(135deg, #2563eb, #1d4ed8);
      color: #fff;
      font-size: 0.95rem;
      font-weight: 700;
      cursor: pointer;
    }}
    button:hover {{ filter: brightness(1.08); }}
    .err-box {{
      background: rgba(239, 68, 68, 0.14);
      border: 1px solid rgba(239, 68, 68, 0.4);
      color: #fca5a5;
      padding: 0.65rem 0.8rem;
      border-radius: 8px;
      font-size: 0.84rem;
      margin-bottom: 0.75rem;
    }}
    .back {{
      display: block;
      text-align: center;
      margin-top: 1rem;
      color: #9ca3af;
      font-size: 0.82rem;
      text-decoration: none;
    }}
    .back:hover {{ color: #fff; }}
  </style>
</head>
<body>
  <form class="card" method="POST" action="/admin">
    <span class="badge">🔐 Admin Portal</span>
    <h2>MITS CAMPUS WEB</h2>
    <p class="sub">Sign in to view student logins, unique users, and live activity.</p>
    {err_html}
    <label for="admin-user">Admin Username</label>
    <input id="admin-user" type="text" name="username" value="admin" placeholder="admin" required autocomplete="off">
    <label for="admin-pass">Admin Password</label>
    <div style="position:relative;">
      <input id="admin-pass" type="password" name="password" placeholder="Enter admin password" required autofocus autocomplete="new-password" style="padding-right:2.6rem;">
      <button type="button" onclick="var p=document.getElementById('admin-pass');p.type=p.type==='password'?'text':'password';this.textContent=p.type==='password'?'👁️':'🙈';" style="position:absolute;right:6px;top:50%;transform:translateY(-50%);width:auto;margin:0;padding:4px 8px;background:transparent;border:none;font-size:1rem;cursor:pointer;" title="Show/Hide Password">👁️</button>
    </div>
    <button type="submit">Sign In &amp; Check Users</button>
    <a class="back" href="/">← Back to Student Login</a>
  </form>
</body>
</html>"""


def render_admin_html(stats, admin_key=""):
    """Renders a self-contained dark HTML dashboard for /admin."""
    s = stats.get("summary", {})
    storage = stats.get("storage", "sqlite")
    warning = stats.get("warning")

    if storage == "postgres":
        badge = '<span class="badge cloud">🟢 Cloud PostgreSQL DB (Permanent)</span>'
        setup_html = ""
    else:
        badge = (
            '<span class="badge local">🟡 Local SQLite DB (Permanent on PC; resets on Render Free restarts unless DATABASE_URL is set)</span>'
        )
        setup_html = """
    <details class="panel">
      <summary style="cursor:pointer;font-weight:700;color:#fcd34d;font-size:0.92rem;">
        💾 Make /admin Permanent Forever on Render (Add Free PostgreSQL DATABASE_URL)
      </summary>
      <ol style="margin:0.75rem 0 0 1.25rem;color:#d1d5db;font-size:0.86rem;line-height:1.65;">
        <li>Create a free PostgreSQL database at <strong>neon.tech</strong> (or Render PostgreSQL) and copy its <code>postgresql://...</code> connection string.</li>
        <li>In <strong>Render Dashboard → Your Service → Environment</strong>, add <code>DATABASE_URL</code> with that connection string and save — tables are created automatically.</li>
      </ol>
    </details>
    """

    warning_html = (
        f'<div class="warn-box">⚠️ {html.escape(str(warning))}</div>'
        if warning
        else ""
    )

    recent_rows = "".join(
        f"""
        <tr>
          <td>{html.escape(r['timeIST'])}</td>
          <td><code>{html.escape(r['username'])}</code></td>
          <td>{html.escape(r['name'])}</td>
          <td>{f"{r['overallPct']}%" if r['overallPct'] is not None else "-"}</td>
          <td><span class="pill {'ok' if r['event'] == 'success' else 'fail'}">{'Success' if r['event'] == 'success' else 'Failed'}</span></td>
          <td>{html.escape(r['device'])}</td>
        </tr>
        """
        for r in stats.get("recentLogins", [])
    ) or '<tr><td colspan="6" class="empty">No login attempts recorded yet.</td></tr>'

    student_rows = "".join(
        f"""
        <tr>
          <td><code>{html.escape(st['username'])}</code></td>
          <td>{html.escape(st['name'])}</td>
          <td><strong>{st['loginCount']}</strong></td>
          <td>{f"{st['lastPct']}%" if st['lastPct'] is not None else "-"}</td>
          <td>{html.escape(st.get('firstSeenIST', '-'))}</td>
          <td>{html.escape(st['lastSeenIST'])}</td>
        </tr>
        """
        for st in stats.get("students", [])
    ) or '<tr><td colspan="6" class="empty">No verified student logins yet.</td></tr>'

    key_qs = f"?key={html.escape(str(admin_key), quote=True)}" if admin_key else ""
    stats_qs = f"?key={html.escape(str(admin_key), quote=True)}" if admin_key else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>MITS CAMPUS WEB — Login Database</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
      background: #0d0f14;
      color: #f3f4f6;
      padding: 1.5rem;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1080px; margin: 0 auto; }}
    .topbar {{
      display: flex; flex-wrap: wrap; justify-content: space-between;
      align-items: center; gap: 1rem; margin-bottom: 1.25rem;
      padding-bottom: 1rem; border-bottom: 1px solid #262933;
    }}
    h1 {{ font-size: 1.35rem; letter-spacing: 0.04em; }}
    .meta {{ color: #9ca3af; font-size: 0.85rem; margin-top: 0.25rem; }}
    .actions {{ display: flex; gap: 0.6rem; flex-wrap: wrap; align-items: center; }}
    .btn {{
      background: #2563eb; color: #fff; text-decoration: none;
      padding: 0.5rem 0.9rem; border-radius: 8px; font-size: 0.85rem; font-weight: 600;
    }}
    .btn.sec {{ background: #1f2430; border: 1px solid #323746; }}
    .badge {{
      display: inline-block; padding: 0.35rem 0.7rem; border-radius: 999px;
      font-size: 0.78rem; font-weight: 600; margin-bottom: 1rem;
    }}
    .badge.cloud {{ background: rgba(16, 185, 129, 0.14); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }}
    .badge.local {{ background: rgba(245, 158, 11, 0.14); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.35); }}
    .warn-box {{
      background: rgba(239, 68, 68, 0.12); border: 1px solid rgba(239, 68, 68, 0.35);
      color: #fca5a5; padding: 0.75rem 1rem; border-radius: 8px; margin-bottom: 1rem; font-size: 0.85rem;
    }}
    .cards {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 0.9rem; margin-bottom: 1.5rem;
    }}
    .card {{
      background: #161922; border: 1px solid #262a36; border-radius: 12px; padding: 1rem;
    }}
    .card .lbl {{ color: #9ca3af; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; }}
    .card .val {{ font-size: 1.75rem; font-weight: 800; margin-top: 0.25rem; color: #fff; }}
    .panel {{
      background: #161922; border: 1px solid #262a36; border-radius: 12px;
      padding: 1rem 1.2rem; margin-bottom: 1.25rem; overflow-x: auto;
    }}
    .panel h2 {{ font-size: 1rem; margin-bottom: 0.8rem; color: #e5e7eb; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; min-width: 560px; }}
    th, td {{ text-align: left; padding: 0.55rem 0.65rem; border-bottom: 1px solid #232734; }}
    th {{ color: #9ca3af; font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }}
    code {{ background: #222633; padding: 0.15rem 0.4rem; border-radius: 5px; color: #93c5fd; }}
    .pill {{ padding: 0.15rem 0.55rem; border-radius: 999px; font-size: 0.75rem; font-weight: 700; }}
    .pill.ok {{ background: rgba(16, 185, 129, 0.15); color: #34d399; }}
    .pill.fail {{ background: rgba(239, 68, 68, 0.15); color: #f87171; }}
    .empty {{ text-align: center; color: #6b7280; padding: 1.5rem; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div>
        <h1>📊 MITS CAMPUS WEB — Login &amp; Usage Database</h1>
        <div class="meta">Updated: {html.escape(stats.get('generatedAtIST', ''))} IST</div>
      </div>
      <div class="actions">
        <a class="btn" href="/admin{key_qs}">🔄 Refresh</a>
        <a class="btn sec" href="/api/stats{stats_qs}" target="_blank">📄 JSON API</a>
        <a class="btn sec" href="/">🏠 Student App</a>
        <a class="btn sec" href="/admin?logout=1">🚪 Logout</a>
      </div>
    </div>

    {badge}
    {warning_html}
    {setup_html}

    <div class="cards">
      <div class="card"><div class="lbl">Unique Students</div><div class="val">{s.get('uniqueStudents', 0)}</div></div>
      <div class="card"><div class="lbl">Successful Logins</div><div class="val">{s.get('totalLogins', 0)}</div></div>
      <div class="card"><div class="lbl">Today's Logins</div><div class="val">{s.get('todayLogins', 0)}</div></div>
      <div class="card"><div class="lbl">App Visits</div><div class="val">{s.get('totalVisits', 0)}</div></div>
      <div class="card"><div class="lbl">Demo Mode Uses</div><div class="val">{s.get('demoUses', 0)}</div></div>
      <div class="card"><div class="lbl">Failed Logins</div><div class="val">{s.get('failedLogins', 0)}</div></div>
    </div>

    <div class="panel">
      <h2>🎓 Unique Students ({len(stats.get('students', []))})</h2>
      <table>
        <thead>
          <tr><th>Roll / USN</th><th>Name</th><th>Logins</th><th>Latest %</th><th>First Seen (IST)</th><th>Last Active (IST)</th></tr>
        </thead>
        <tbody>{student_rows}</tbody>
      </table>
    </div>

    <div class="panel">
      <h2>🕒 Recent Login Activity (Last {len(stats.get('recentLogins', []))})</h2>
      <table>
        <thead>
          <tr><th>Time (IST)</th><th>Roll / USN</th><th>Name</th><th>Attendance</th><th>Status</th><th>Device</th></tr>
        </thead>
        <tbody>{recent_rows}</tbody>
      </table>
    </div>
  </div>
</body>
</html>
"""
