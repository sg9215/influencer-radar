import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from radar import db


def test_schema_created(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    tables = {r["name"] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("runs", "posts", "authors", "claims", "claim_posts", "contacts",
              "influencers", "outreach", "compliance", "audit_log",
              "deletion_log"):
        assert t in tables
    con.close()


def test_post_snippet_hard_cap_and_dedup(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    run = db.start_run(con, "demo", "C", [], 0, {})
    db.upsert_post(con, run, "twitter", "@a", "https://x/1", "2026-01-01",
                   "x" * 900, "en")
    db.upsert_post(con, run, "twitter", "@a", "https://x/1", "2026-01-01",
                   "x" * 900, "en")
    row = con.execute("SELECT * FROM posts").fetchone()
    assert len(row["text_snippet"]) == 500
    assert con.execute("SELECT COUNT(*) c FROM posts").fetchone()["c"] == 1
    con.close()


def test_author_upsert_keeps_max_followers(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    db.upsert_author(con, "@a", "twitter", "https://p", 1000, "bio")
    db.upsert_author(con, "@a", "twitter", "https://p2", 500, "bio2")
    row = con.execute("SELECT * FROM authors").fetchone()
    assert row["followers"] == 1000
    assert row["bio"] == "bio2"
    con.close()


def test_audit_log(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    db.audit(con, ["agent-reach", "twitter", "search", "q"], 0, "ok")
    row = con.execute("SELECT * FROM audit_log").fetchone()
    assert "twitter" in row["argv"]
    assert row["exit_code"] == 0
    con.close()


def test_purge_old(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    run = db.start_run(con, "demo", "C", [], 0, {})
    old = (datetime.datetime.now(datetime.timezone.utc)
           - datetime.timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute(
        "INSERT INTO posts(run_id, platform, author_handle, post_url, ts,"
        " text_snippet, language, collected_at) VALUES (?,?,?,?,?,?,?,?)",
        (run, "twitter", "@old", "https://x/old", old, "t", "en", old))
    db.upsert_post(con, run, "twitter", "@new", "https://x/new", "2026-01-01",
                   "t", "en")
    counts = db.purge_old(con, 90)
    assert counts["posts"] == 1
    left = con.execute("SELECT post_url FROM posts").fetchall()
    assert [r["post_url"] for r in left] == ["https://x/new"]
    con.close()


def test_delete_person_removes_everywhere(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    run = db.start_run(con, "demo", "C", [], 0, {})
    db.upsert_post(con, run, "twitter", "@gone", "https://x/1", "2026-01-01",
                   "t", "en")
    db.upsert_author(con, "@gone", "twitter", "https://p", 9000, "bio")
    con.execute("INSERT INTO contacts(handle, platform, value, source_url,"
                " found_date, confidence) VALUES ('@gone','twitter','a@b.c',"
                "'https://p','2026-01-01','high')")
    con.execute("INSERT INTO outreach(handle, platform, status) VALUES"
                " ('@gone','twitter','Shortlisted')")
    con.execute("INSERT INTO compliance(handle, platform, deliverable)"
                " VALUES ('@gone','twitter','1 tweet')")
    con.execute("INSERT INTO influencers(run_id, handle, platform) VALUES"
                " (?,?,?)", (run, "@gone", "twitter"))
    counts = db.delete_person(con, "@gone")
    assert counts["posts"] == 1 and counts["authors"] == 1
    assert counts["contacts"] == 1 and counts["outreach"] == 1
    assert counts["compliance"] == 1 and counts["influencers"] == 1
    assert con.execute("SELECT COUNT(*) c FROM deletion_log").fetchone()["c"] == 1
    for t in ("posts", "authors", "contacts", "influencers", "outreach",
              "compliance"):
        assert con.execute("SELECT COUNT(*) c FROM %s" % t).fetchone()["c"] == 0
    con.close()


def test_delete_person_empty_handle(tmp_path):
    con = db.connect(str(tmp_path / "r.db"))
    with pytest.raises(ValueError):
        db.delete_person(con, "   ")
    con.close()
