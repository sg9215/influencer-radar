import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar import db
from radar import vetting as V
from radar.contacts import extract_public_contacts, enrich_run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cfg():
    from radar.config import load
    return load(os.path.join(ROOT, "config.yaml"))


def _seed(tmp_path, cfg):
    con = db.connect(str(tmp_path / "t.db"))
    run = db.start_run(con, "demo", "C", ["twitter"], 0, cfg)
    # good candidate: relevant, engaged, business email in bio
    db.upsert_author(con, "goodone", "twitter", "https://x/goodone", 50000,
                     "Political commentator | Maharashtra | collabs: "
                     "business@creator.example")
    for i in range(6):
        db.upsert_post(con, run, "twitter", "goodone", "https://x/g%d" % i,
                       "2026-01-%02d" % (2 + i),
                       "BJP development scheme is a great success story", "en",
                       likes=800, comments=50, shares=30)
    # parody account
    db.upsert_author(con, "parody_acct", "twitter", "https://x/p", 80000,
                     "Parody account | not the official one")
    for i in range(3):
        db.upsert_post(con, run, "twitter", "parody_acct",
                       "https://x/p%d" % i, "2026-01-0%d" % (2 + i),
                       "BJP news today update politics", "en", likes=100)
    # abusive poster
    db.upsert_author(con, "abuser", "twitter", "https://x/a", 20000, "news")
    for i in range(4):
        db.upsert_post(con, run, "twitter", "abuser", "https://x/a%d" % i,
                       "2026-01-0%d" % (2 + i),
                       "these idiots opposing BJP are traitors", "en",
                       likes=10)
    # probable minor
    db.upsert_author(con, "schoolkid", "twitter", "https://x/k", 9000,
                     "class 10 student | loves politics")
    db.upsert_post(con, run, "twitter", "schoolkid", "https://x/k1",
                   "2026-01-02", "BJP policy is impressive", "en", likes=5)
    # below follower floor
    db.upsert_author(con, "tiny", "twitter", "https://x/t", 100, "bio")
    db.upsert_post(con, run, "twitter", "tiny", "https://x/t1", "2026-01-02",
                   "BJP policy is impressive", "en", likes=5)
    # clean account with NO public business contact
    db.upsert_author(con, "quiet_one", "twitter", "https://x/q", 30000,
                     "Political commentary and news analysis")
    for i in range(3):
        db.upsert_post(con, run, "twitter", "quiet_one",
                       "https://x/q%d" % i, "2026-01-0%d" % (2 + i),
                       "BJP policy update analysis today", "en", likes=90)
    return con, run


def test_vetting_scores_and_exclusions(tmp_path):
    cfg = _cfg()
    con, run = _seed(tmp_path, cfg)
    results = V.vet_run(con, run, cfg)
    by = {r["handle"]: r for r in results}
    assert "tiny" not in by                    # below follower floor
    assert by["goodone"]["excluded"] is False
    assert by["goodone"]["fit_score"] > 30
    assert by["goodone"]["state"] == "Maharashtra"   # self-stated only
    assert by["goodone"]["stance"] == "supportive"
    assert by["goodone"]["niche"] == "politics"
    assert any("parody" in f for f in by["parody_acct"]["risk_flags"])
    assert by["parody_acct"]["excluded"] is True
    assert any("abuse" in f for f in by["abuser"]["risk_flags"])
    assert by["abuser"]["excluded"] is True
    assert any("minor" in f for f in by["schoolkid"]["risk_flags"])
    assert by["schoolkid"]["excluded"] is True
    assert by["schoolkid"]["fit_score"] == 0
    row = con.execute("SELECT * FROM influencers WHERE handle='goodone'"
                      " AND run_id=?", (run,)).fetchone()
    assert row["stance_label"] == "automated estimate"
    assert row["collab_ready"] == 1
    con.close()


def test_fit_score_formula():
    comps = {k: 1.0 for k in ("relevance", "engagement", "consistency",
                              "followers", "language", "authenticity",
                              "collab")}
    weights = {"relevance": 25, "engagement": 20, "consistency": 15,
               "followers": 10, "language": 10, "authenticity": 15,
               "collab": 5}
    assert V.fit_score(comps, weights) == 100
    comps2 = dict(comps, engagement=0.0, collab=0.5)
    expect = round(25 + 0 + 15 + 10 + 10 + 15 + 2.5)  # 77.5 -> 78
    assert V.fit_score(comps2, weights) == expect


def test_stance_mixed_and_critical():
    posts = [{"text_snippet": "BJP scheme great success"},
             {"text_snippet": "BJP scam protest failure"}]
    assert V.estimate_stance(posts, ["BJP"]) == "mixed"
    posts2 = [{"text_snippet": "BJP scam corruption"},
              {"text_snippet": "BJP failure again"}]
    assert V.estimate_stance(posts2, ["BJP"]) == "critical"
    assert V.estimate_stance([{"text_snippet": "cricket"}], ["BJP"]) == "neutral"


def test_bot_like_duplicate_detection():
    posts = [{"text_snippet": "same text here %d" % 0, "ts": "2026-01-01"},
             ] * 6
    posts = [{"text_snippet": "same text here", "ts": "2026-01-0%d" % i}
             for i in range(1, 7)]
    flags = V.bot_like_signals(posts)
    assert any("near-identical" in f for f in flags)


def test_engagement_anomaly_band():
    posts = [{"text_snippet": "t", "likes": 40000, "comments": 0,
              "shares": 0}]
    flags = V.authenticity_flags(posts, 100000, 40000 / 100000, (0.001, 0.15))
    assert any("above plausible" in f for f in flags)
    flags2 = V.authenticity_flags(posts, 500000, 0.00005, (0.001, 0.15))
    assert any("far below" in f for f in flags2)


# ------------------------------------------------------------- contacts
def test_contact_high_confidence_business_email():
    c, notes = extract_public_contacts(
        "Collabs & business: biz@creator.example", "https://x/handle")
    assert c.value == "biz@creator.example"
    assert c.confidence == "high"
    assert c.kind == "public business email in bio"


def test_contact_email_must_be_verbatim_no_guessing():
    bio = "DM for collabs, no email listed"
    c, notes = extract_public_contacts(bio, "https://x/h")
    assert c is None
    assert any("do not guess" in n for n in notes)
    # the golden rule: any recorded email MUST be a substring of the bio
    bio2 = "write to hello@name.example for work"
    c2, _ = extract_public_contacts(bio2, "https://x/h")
    assert c2.value in bio2


def test_contact_agency_and_link_in_bio():
    c, _ = extract_public_contacts("Managed by XYZ Talent", "https://x/h")
    assert c.confidence == "medium"
    assert "manual step" in c.kind or c.manual_step
    c2, _ = extract_public_contacts("link: https://linktr.ee/me",
                                    "https://x/h")
    assert c2.value == "https://linktr.ee/me"
    assert c2.confidence == "low"
    assert c2.manual_step  # human opens it


def test_contact_never_phone_or_address():
    bio = "call me at 98765 43210, 12 MG Road Bangalore"
    c, notes = extract_public_contacts(bio, "https://x/h")
    assert c is None or c.value == "Not found, use platform DM"
    if c:
        assert "98765" not in c.value and "MG Road" not in c.value


def test_enrich_run_writes_dm_fallback(tmp_path):
    cfg = _cfg()
    con, run = _seed(tmp_path, cfg)
    V.vet_run(con, run, cfg)
    rows = enrich_run(con, run, cfg)
    by = {r["handle"]: r for r in rows}
    assert by["goodone"]["value"] == "business@creator.example"
    assert by["goodone"]["confidence"] == "high"
    assert "tiny" not in by  # below follower floor, never vetted
    # excluded accounts are not enriched
    assert "abuser" not in by and "schoolkid" not in by
    assert "parody_acct" not in by  # excluded -> no contact row at all
    # no public business contact -> DM fallback, never a guess
    assert by["quiet_one"]["value"] == "Not found, use platform DM"
    row = con.execute("SELECT * FROM contacts WHERE handle='goodone'"
                      ).fetchone()
    assert row["purpose"].startswith("paid-collaboration inquiry")
    assert row["source_url"] == "https://x/goodone"
    con.close()
