import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar import db
from radar.diffing import diff_runs, find_duplicates, one_page_report


def _mk_run(con, run_id, rows):
    for handle, platform, url, flags, excluded in rows:
        con.execute(
            "INSERT OR REPLACE INTO influencers(run_id, handle, platform,"
            " profile_url, followers, fit_score, risk_flags, excluded)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (run_id, handle, platform, url, 1000, 60,
             '{"flags": %s}' % flags, excluded))


def test_diff_new_dropped_risk_changed(tmp_path):
    con = db.connect(str(tmp_path / "t.db"))
    _mk_run(con, 1, [
        ("alpha", "twitter", "https://x/alpha", "[]", 0),
        ("beta", "twitter", "https://x/beta", '["engagement rate high"]', 0),
        ("gamma", "twitter", "https://x/gamma", "[]", 0),
    ])
    _mk_run(con, 2, [
        ("alpha", "twitter", "https://x/alpha", "[]", 0),
        ("beta", "twitter", "https://x/beta", "[]", 0),
        ("delta", "twitter", "https://x/delta", "[]", 0),
    ])
    d = diff_runs(con, 1, 2)
    assert d["new"] == ["delta (twitter)"]
    assert d["dropped"] == ["gamma (twitter)"]
    assert len(d["risk_changed"]) == 1
    assert d["risk_changed"][0]["handle"] == "beta"
    assert d["risk_changed"][0]["removed"] == ["engagement rate high"]
    con.close()


def test_diff_ignores_excluded_rows(tmp_path):
    con = db.connect(str(tmp_path / "t.db"))
    _mk_run(con, 1, [("bad", "twitter", "u", "[]", 1)])
    _mk_run(con, 2, [("bad", "twitter", "u", "[]", 1)])
    d = diff_runs(con, 1, 2)
    assert d["new"] == [] and d["dropped"] == []
    con.close()


def test_duplicates_same_handle_and_same_url(tmp_path):
    con = db.connect(str(tmp_path / "t.db"))
    _mk_run(con, 1, [
        ("same", "twitter", "https://x/same", "[]", 0),
        ("same", "youtube", "https://y/same", "[]", 0),
        ("one", "twitter", "https://shared.example/p", "[]", 0),
        ("two", "reddit", "https://shared.example/p", "[]", 0),
    ])
    dups = find_duplicates(con, 1)
    kinds = {d["type"] for d in dups}
    assert "same handle on multiple platforms" in kinds
    assert "same profile URL under different handles" in kinds
    con.close()


def test_one_page_report_content(tmp_path):
    con = db.connect(str(tmp_path / "t.db"))
    run = db.start_run(con, "demo", "C", [], 0, {})
    db.upsert_author(con, "vetted_star", "twitter", "https://x/star", 50000,
                     "commentator | collabs: star@demo.example")
    db.upsert_post(con, run, "twitter", "vetted_star", "https://x/p1",
                   "2026-01-02", "client topic great success post", "en",
                   likes=500)
    con.execute(
        "INSERT INTO influencers(run_id, handle, platform, profile_url,"
        " followers, engagement_rate, language, state, niche, stance,"
        " stance_label, relevance, consistency, fit_score, risk_flags,"
        " collab_ready, excluded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run, "vetted_star", "twitter", "https://x/star", 50000, 0.01, "en",
         "Maharashtra", "politics", "supportive", "automated estimate",
         0.9, 0.5, 82, '{"flags":["engagement rate high"],'
         '"evidence":["https://x/p1"]}', 1, 0))
    con.execute(
        "INSERT INTO contacts(handle, platform, value, source_url,"
        " found_date, confidence) VALUES ('vetted_star','twitter',"
        "'star@demo.example','https://x/star','2026-01-02','high')")
    text = one_page_report(con, run, "vetted_star")
    assert "vetted_star" in text
    assert "82 / 100" in text
    assert "automated estimate" in text
    assert "https://x/p1" in text            # evidence link
    assert "star@demo.example" in text       # public contact
    assert "Maharashtra" in text
    assert "human must review" in text
    assert one_page_report(con, run, "nobody") is None
    con.close()
