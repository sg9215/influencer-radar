"""Offline self-check: engine invariants + a full synthetic demo
pipeline run. No network, no agent-reach, no real data."""
import os
import re
import tempfile

from . import __version__
from .templates import render, list_templates, SUPPORTED

SECRET_SHAPES = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
]


def _check(msg, ok, detail=""):
    return ok, "  [%s] %s%s" % ("PASS" if ok else "FAIL", msg,
                                (" - " + detail) if detail and not ok else "")


def run_selfcheck(cfg, db_path="radar.db"):
    lines = ["Influencer Radar self-check v%s" % __version__]
    ok_all = True

    # 1. config sanity
    ok = bool(cfg and cfg.get("client", {}).get("name"))
    ok_all &= ok
    lines.append(_check("config loaded and has a client", ok)[1])

    # 2. templates exist for all 11 languages and pass disclosure checks
    have = list_templates()
    ok = set(have) == set(SUPPORTED)
    ok_all &= ok
    lines.append(_check("11 outreach templates present (%s)" %
                        ", ".join(have), ok)[1])
    for lang in have:
        try:
            text = render(lang, "@demo_handle", "Demo Client", "Demo Agency",
                          "Demo Sender", date="2026-01-01")
            ok = ("paid partnership" in text.lower()
                  and "Demo Client" in text)
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            ok = False
            text = str(exc)
        ok_all &= ok
        lines.append(_check("template %s names sponsor + paid partnership"
                            % lang, ok)[1])

    # 3. read-only guard: write verbs refused
    from .reach import validate_command, WriteRefused
    refused = True
    for verb in ("post", "tweet", "dm", "like", "follow", "comment"):
        try:
            validate_command(["twitter", verb, "x"])
            refused = False
        except WriteRefused:
            pass
    ok_all &= refused
    lines.append(_check("write actions refused by the read-only guard",
                        refused)[1])

    # 4. database schema initialises cleanly
    from . import db
    with tempfile.TemporaryDirectory() as tmp:
        con = db.connect(os.path.join(tmp, "s.db"))
        tables = {r["name"] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        need = {"runs", "posts", "authors", "claims", "claim_posts",
                "contacts", "influencers", "outreach", "compliance",
                "audit_log", "deletion_log"}
        ok = need <= tables
        ok_all &= ok
        lines.append(_check("database schema initialises (%d tables)"
                            % len(tables), ok)[1])
        con.close()

    # 5. no secret-shaped strings in the working config
    dirty = []
    for key, val in (cfg or {}).items():
        text = str(val)
        for pat in SECRET_SHAPES:
            if pat.search(text):
                dirty.append(key)
    ok = not dirty
    ok_all &= ok
    lines.append(_check("no secret-shaped strings in config", ok,
                        ", ".join(dirty))[1])

    # 6. full synthetic pipeline (demo) end to end
    from .demo import run_demo
    with tempfile.TemporaryDirectory() as tmp:
        summary = run_demo(os.path.join(tmp, "demo.db"), tmp)
        ok = (summary["ok"] and summary["vetted"] >= 5
              and summary["claims"] >= 2
              and os.path.isfile(summary["workbook"])
              and os.path.isfile(summary["digest"]))
        # exclusions must include the planted risk accounts
        ok &= all(h in summary["excluded"] for h in
                  ("demo_parody_page", "demo_rumor_mill", "demo_schoolkid"))
        ok_all &= ok
        lines.append(_check("synthetic demo pipeline runs end to end "
                            "(%d vetted, %d claims, excluded: %s)" % (
                                summary["vetted"], summary["claims"],
                                ", ".join(summary["excluded"])), ok)[1])

    # 7. openpyxl availability for Excel output
    try:
        import openpyxl  # noqa: F401
        ok = True
        detail = ""
    except ImportError:
        ok, detail = False, "pip install openpyxl"
    ok_all &= ok
    lines.append(_check("openpyxl available for Excel output", ok,
                        detail)[1])

    return ok_all, lines
