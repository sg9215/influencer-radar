"""SQLite storage for Influencer Radar.

One database per project (default: radar.db). Stores ONLY public data:
post metadata, public profile fields, self-stated bio info, scores and
workflow state. Every agent-reach invocation is written to audit_log.
"""
import datetime
import json
import os
import sqlite3

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'live',
    client TEXT NOT NULL,
    platforms_working TEXT NOT NULL DEFAULT '',
    request_count INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    argv TEXT NOT NULL,
    exit_code INTEGER,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    author_handle TEXT NOT NULL,
    post_url TEXT NOT NULL UNIQUE,
    ts TEXT NOT NULL DEFAULT '',
    text_snippet TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'en',
    likes INTEGER NOT NULL DEFAULT 0,
    comments INTEGER NOT NULL DEFAULT 0,
    shares INTEGER NOT NULL DEFAULT 0,
    views INTEGER NOT NULL DEFAULT 0,
    injection_flag INTEGER NOT NULL DEFAULT 0,
    collected_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_run ON posts(run_id);
CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author_handle);
CREATE TABLE IF NOT EXISTS authors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,
    profile_url TEXT NOT NULL DEFAULT '',
    followers INTEGER NOT NULL DEFAULT 0,
    bio TEXT NOT NULL DEFAULT '',
    account_age_days INTEGER,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    UNIQUE(handle, platform)
);
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_uid TEXT NOT NULL UNIQUE,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unverified',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    volume INTEGER NOT NULL DEFAULT 0,
    velocity TEXT NOT NULL DEFAULT 'steady',
    sentiment TEXT NOT NULL DEFAULT 'neutral',
    sentiment_label TEXT NOT NULL DEFAULT 'automated estimate',
    platforms TEXT NOT NULL DEFAULT '',
    languages TEXT NOT NULL DEFAULT '',
    states TEXT NOT NULL DEFAULT '',
    sources_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS claim_posts (
    claim_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    PRIMARY KEY (claim_id, post_id)
);
CREATE TABLE IF NOT EXISTS influencers (
    run_id INTEGER NOT NULL,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,
    profile_url TEXT NOT NULL DEFAULT '',
    followers INTEGER NOT NULL DEFAULT 0,
    engagement_rate REAL NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT '',
    niche TEXT NOT NULL DEFAULT '',
    stance TEXT NOT NULL DEFAULT 'neutral',
    stance_label TEXT NOT NULL DEFAULT 'automated estimate',
    relevance REAL NOT NULL DEFAULT 0,
    consistency REAL NOT NULL DEFAULT 0,
    fit_score INTEGER NOT NULL DEFAULT 0,
    risk_flags TEXT NOT NULL DEFAULT '[]',
    collab_ready INTEGER NOT NULL DEFAULT 0,
    contact_value TEXT NOT NULL DEFAULT '',
    contact_source TEXT NOT NULL DEFAULT '',
    contact_confidence TEXT NOT NULL DEFAULT '',
    excluded INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, handle, platform)
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,
    value TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    found_date TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'low',
    purpose TEXT NOT NULL DEFAULT 'paid-collaboration inquiry for client campaign',
    manual_step TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS outreach (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Shortlisted',
    owner TEXT NOT NULL DEFAULT '',
    last_contact_date TEXT NOT NULL DEFAULT '',
    next_followup TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    UNIQUE(handle, platform)
);
CREATE TABLE IF NOT EXISTS compliance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,
    deliverable TEXT NOT NULL DEFAULT '',
    post_url TEXT NOT NULL DEFAULT '',
    amount REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'INR',
    payment_status TEXT NOT NULL DEFAULT 'Pending',
    disclosure_present TEXT NOT NULL DEFAULT 'N',
    disclosure_checked_date TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS deletion_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'all personal data'
);
"""


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def norm_handle(handle):
    """Normalise a platform handle for storage: trim, strip leading @,
    keep only the first whitespace-delimited token (handles never contain
    spaces), cap length. Handles are stored WITHOUT the leading @."""
    h = (handle or "").strip().lstrip("@")
    parts = h.split()
    h = parts[0] if parts else ""
    return h[:120]


def connect(path):
    """Open (and migrate if needed) the database. Parent dirs are created."""
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def audit(con, argv, exit_code=None, note=""):
    """Append one agent-reach invocation to the audit log."""
    con.execute(
        "INSERT INTO audit_log(ts, argv, exit_code, note) VALUES (?,?,?,?)",
        (now(), json.dumps(list(argv)), exit_code, note[:500]))
    con.commit()


def start_run(con, mode, client, platforms_working, request_count, config):
    cur = con.execute(
        "INSERT INTO runs(started_at, mode, client, platforms_working,"
        " request_count, config_json) VALUES (?,?,?,?,?,?)",
        (now(), mode, client, json.dumps(platforms_working), request_count,
         json.dumps(config)))
    con.commit()
    return cur.lastrowid


def upsert_post(con, run_id, platform, author_handle, post_url, ts, snippet,
                language, likes=0, comments=0, shares=0, views=0,
                injection_flag=0):
    """Insert a post; duplicates by URL are ignored. Snippet hard-capped at
    500 chars regardless of caller."""
    cur = con.execute(
        "INSERT OR IGNORE INTO posts(run_id, platform, author_handle,"
        " post_url, ts, text_snippet, language, likes, comments, shares,"
        " views, injection_flag, collected_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, platform, norm_handle(author_handle), post_url[:600], ts or "",
         snippet[:500], language, int(likes or 0), int(comments or 0),
         int(shares or 0), int(views or 0), int(injection_flag), now()))
    con.commit()
    return cur.lastrowid


def upsert_author(con, handle, platform, profile_url="", followers=0, bio="",
                  account_age_days=None):
    con.execute(
        "INSERT INTO authors(handle, platform, profile_url, followers, bio,"
        " account_age_days, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?)"
        " ON CONFLICT(handle, platform) DO UPDATE SET profile_url=excluded"
        ".profile_url, followers=MAX(authors.followers, excluded.followers),"
        " bio=excluded.bio, account_age_days=COALESCE(excluded"
        ".account_age_days, authors.account_age_days), last_seen=excluded"
        ".last_seen",
        (norm_handle(handle), platform, profile_url[:600], int(followers or 0),
         (bio or "")[:600], account_age_days, now(), now()))
    con.commit()


def purge_old(con, retention_days):
    """DPDP-aligned retention purge. Deletes posts, contacts and claims data
    older than retention_days. Returns counts per table."""
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=retention_days)).strftime(
                  "%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for table, col in (("posts", "collected_at"), ("contacts", "found_date")):
        cur = con.execute("DELETE FROM %s WHERE %s < ?" % (table, col),
                          (cutoff,))
        out[table] = cur.rowcount
    # claims whose every supporting post is gone
    con.execute(
        "DELETE FROM claims WHERE last_seen < ?", (cutoff,))
    out["claims"] = con.execute(
        "SELECT changes()").fetchone()[0]
    con.execute(
        "DELETE FROM claim_posts WHERE claim_id NOT IN (SELECT id FROM claims)")
    con.commit()
    return out


PERSON_TABLES = (
    ("posts", "author_handle"),
    ("authors", "handle"),
    ("contacts", "handle"),
    ("influencers", "handle"),
    ("outreach", "handle"),
    ("compliance", "handle"),
    ("claims", None),  # handled via claim_posts below
)


def delete_person(con, handle):
    """`delete-person <handle>`: remove every stored row about a handle
    across all tables, and record the deletion. Returns per-table counts.
    Matches both '@handle' and 'handle' spellings for safety."""
    h = norm_handle(handle)
    if not h:
        raise ValueError("handle must not be empty")
    forms = (h, "@" + h)
    out = {}
    for table, col in PERSON_TABLES:
        if col is None:
            continue
        cur = con.execute(
            "DELETE FROM %s WHERE %s IN (?, ?)" % (table, col), forms)
        out[table] = cur.rowcount
    # claims: drop the claim-post links of deleted posts, then claims that
    # lost all their evidence posts
    con.execute(
        "DELETE FROM claim_posts WHERE post_id NOT IN (SELECT id FROM posts)")
    gone = con.execute(
        "DELETE FROM claims WHERE id NOT IN (SELECT DISTINCT claim_id FROM"
        " claim_posts)").rowcount
    out["claims"] = gone
    con.execute(
        "INSERT INTO deletion_log(handle, deleted_at, scope) VALUES (?,?,?)",
        (h, now(), "all personal data for handle"))
    con.commit()
    return out
