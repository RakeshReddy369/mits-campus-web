#!/usr/bin/env python3
"""
MITS CAMPUS WEB - Login & Usage Analytics Database
Supports local SQLite out-of-the-box and persistent Supabase Cloud DB
when SUPABASE_URL + SUPABASE_KEY environment variables are configured.
Never stores passwords.
"""

import os
import json
import hmac
import html
import time
import hashlib
import sqlite3
import threading
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IST_OFFSET = timezone(timedelta(hours=5, minutes=30))
_DB_LOCK = threading.Lock()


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


def _get_supabase_config():
    """Returns normalized (url, key) if Supabase cloud credentials are set, else (None, None)."""
    url = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
    key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_KEY", "").strip()
    ).strip('"').strip("'")

    if not url or not key:
        return None, None

    # Auto-fix if user pasted Supabase dashboard URL (https://supabase.com/dashboard/project/<ref>/...)
    if "supabase.com/dashboard/project/" in url:
        ref = url.split("supabase.com/dashboard/project/")[-1].split("/")[0].split("?")[0]
        if ref:
            url = f"https://{ref}.supabase.co"

    if not url.startswith("http://") and not url.startswith("https://"):
        url = f"https://{url}"

    for suffix in ("/rest/v1", "/rest"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]

    return url.rstrip("/"), key


def get_admin_user():
    """Returns configured admin username for /admin login."""
    return (os.environ.get("ADMIN_USER") or "admin").strip() or "admin"


def get_admin_key():
    """Returns configured admin access key / password for /admin and /api/stats."""
    val = (
        os.environ.get("ADMIN_KEY")
        or os.environ.get("ADMIN_PASS")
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


def _ensure_sqlite_schema(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS login_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            username TEXT DEFAULT '',
            student_name TEXT DEFAULT '',
            overall_pct REAL,
            user_agent TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_login_logs_event ON login_logs(event_type)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_login_logs_created ON login_logs(created_at)"
    )
    conn.commit()


def _insert_sqlite(payload):
    with _DB_LOCK:
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            _ensure_sqlite_schema(conn)
            conn.execute(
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
            )
            conn.commit()
            conn.close()
        except Exception:
            pass


def _supabase_request(method, endpoint, body=None, extra_headers=None):
    url, key = _get_supabase_config()
    if not url:
        return None, None

    full_url = f"{url}/rest/v1/{endpoint}"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)

    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(full_url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        raw = resp.read().decode("utf-8")
        content_range = resp.headers.get("Content-Range", "")
        parsed = json.loads(raw) if raw else None
        return parsed, content_range


def _insert_supabase(payload):
    try:
        _supabase_request(
            "POST",
            "login_logs",
            body=payload,
            extra_headers={"Prefer": "return=minimal"},
        )
    except Exception:
        pass


def log_event(
    event_type,
    username="",
    student_name="",
    overall_pct=None,
    user_agent="",
    async_cloud=True,
):
    """Records a usage/login event to SQLite and (if configured) Supabase."""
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

    _insert_sqlite(payload)

    supa_url, _ = _get_supabase_config()
    if supa_url:
        if async_cloud:
            threading.Thread(
                target=_insert_supabase, args=(payload,), daemon=True
            ).start()
        else:
            _insert_supabase(payload)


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


def get_stats(limit=50):
    """Fetches aggregated login and usage metrics from Supabase or SQLite."""
    supa_url, _ = _get_supabase_config()
    warning = None

    if supa_url:
        try:
            rows, _ = _supabase_request(
                "GET",
                "login_logs?select=event_type,username,student_name,overall_pct,user_agent,created_at&order=created_at.desc&limit=2000",
            )
            if isinstance(rows, list):
                return _summarize_rows(rows, "supabase", limit=limit)
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            if exc.code == 404 and ("login_logs" in err_body or "schema cache" in err_body):
                warning = (
                    "Table 'login_logs' does not exist in Supabase yet. "
                    "Open Supabase -> SQL Editor -> run the CREATE TABLE login_logs SQL, then refresh."
                )
            else:
                detail = err_body[:160] if err_body else str(exc)
                warning = f"Supabase HTTP {exc.code} ({supa_url}): {detail}. Showing local SQLite fallback."
        except Exception as exc:
            warning = f"Supabase query failed ({exc}); showing local SQLite fallback."

    # SQLite fallback
    with _DB_LOCK:
        rows = []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            _ensure_sqlite_schema(conn)
            conn.row_factory = sqlite3.Row
            cur = conn.execute(
                """
                SELECT event_type, username, student_name, overall_pct, user_agent, created_at
                FROM login_logs
                ORDER BY id DESC
                LIMIT 2000
                """
            )
            rows = [dict(r) for r in cur.fetchall()]
            conn.close()
        except Exception as exc:
            warning = f"SQLite read error: {exc}"

    return _summarize_rows(rows, "sqlite", limit=limit, warning=warning)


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

    if storage == "supabase":
        badge = '<span class="badge cloud">🟢 Supabase Cloud DB (Persistent)</span>'
    else:
        badge = (
            '<span class="badge local">🟡 Local SQLite DB (Resets on Render Sleep/Redeploy — Set SUPABASE_URL &amp; SUPABASE_KEY for permanent storage)</span>'
        )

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
          <td>{html.escape(st['lastSeenIST'])}</td>
        </tr>
        """
        for st in stats.get("students", [])
    ) or '<tr><td colspan="5" class="empty">No verified student logins yet.</td></tr>'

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
          <tr><th>Roll / USN</th><th>Name</th><th>Logins</th><th>Latest %</th><th>Last Active (IST)</th></tr>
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
