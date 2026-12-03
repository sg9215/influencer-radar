"""Command-line interface for Influencer Radar.

Every command is read-only with respect to social platforms. The only
writes are to the local SQLite database, local report files and stdout.
"""
import argparse
import json
import os
import sys

from . import __version__, DISCLAIMER
from . import db

DEFAULT_DB = "radar.db"
DEFAULT_CONFIG = "config.yaml"


def _load_config(path):
    from .config import load, warn_yaml
    warn_yaml()
    try:
        return load(path)
    except Exception as exc:
        sys.stderr.write("Config error: %s\n" % exc)
        raise SystemExit(2)


def _connect(path):
    return db.connect(path)


def _safe_out_path(path, allow_outside=False):
    """Refuse '..' traversal and (without a flag) absolute paths outside
    the current directory, so an agent cannot be tricked into writing
    reports somewhere unexpected."""
    if ".." in path.split(os.sep) or ".." in path.split("/"):
        raise SystemExit("refusing output path with '..': %s" % path)
    if os.path.isabs(path) and not allow_outside:
        inside = os.path.commonpath(
            [os.path.abspath(path), os.getcwd()]) == os.getcwd()
        if not inside:
            raise SystemExit(
                "refusing absolute output path outside the working "
                "directory (use --allow-outside to override): %s" % path)
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    return path


def _latest_run(con):
    row = con.execute(
        "SELECT id FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        raise SystemExit("no runs yet - run 'collect' or 'demo' first")
    return row["id"]


# ------------------------------------------------------------- commands
def cmd_doctor(args, cfg):
    from .reach import Reach, RateLimiter, not_installed_guidance
    con = _connect(args.db)
    reach = Reach(audit_fn=lambda a, c, n: db.audit(con, a, c, n),
                  limiter=RateLimiter(1, 0))
    info = reach.doctor()
    if not info["installed"]:
        print(not_installed_guidance())
        con.close()
        return 1
    print("agent-reach is installed.")
    print("Backend reported: %s" % (info["backend"] or "unknown"))
    if info["platforms"]:
        print("\nPlatforms:")
        for p, ok in sorted(info["platforms"].items()):
            print("  %-14s %s" % (p, "WORKING" if ok else "not working"))
        wanted = set(cfg["collection"]["platforms"])
        missing = wanted - {p for p, ok in info["platforms"].items() if ok}
        if missing:
            print("\nWARNING: configured but not working: %s" %
                  ", ".join(sorted(missing)))
            print("Login-based platforms need a session in agent-reach.")
            print("Use a DEDICATED SECONDARY account - automation on your")
            print("main account can get it restricted or banned.")
    else:
        print("Doctor produced no platform list (raw output below):")
        print(info["raw"][:500])
    con.close()
    return 0


def cmd_collect(args, cfg):
    from .collect import collect
    con = _connect(args.db)
    summary = collect(con, cfg, dry_run=args.dry_run, verbose=True)
    con.close()
    if not summary.get("ok"):
        print(summary.get("guidance", "collection failed"))
        return 1
    if summary.get("dry_run"):
        print("Dry run - %d queries planned, nothing executed:"
              % len(summary["planned"]))
        for line in summary["planned"][:20]:
            print("  %s" % line)
        return 0
    print("Run %d: %d posts, %d authors, %d injection-flagged,"
          " %d agent-reach calls." % (
              summary["run_id"], summary["posts"], summary["authors"],
              summary["injection_flagged"], summary["request_count"]))
    print("Platforms working: %s" %
          ", ".join(summary["platforms_working"]) or "none")
    if summary["platforms_skipped"]:
        print("Skipped (not working): %s" %
              ", ".join(summary["platforms_skipped"]))
    return 0


def cmd_narratives(args, cfg):
    from .narratives import build_claims
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    claims = build_claims(con, run, cfg)
    con.close()
    print("Run %d: %d claims." % (run, len(claims)))
    for c in claims:
        print("  %s [%s] vol=%d %s - %s" % (
            c["claim_uid"], c["status"], c["volume"], c["velocity"],
            c["summary"][:70]))
    return 0


def cmd_digest(args, cfg):
    from .narratives import weekly_digest
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    text, _claims = weekly_digest(con, run, cfg)
    con.close()
    out = _safe_out_path(args.out, args.allow_outside)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("Weekly digest written: %s" % out)
    return 0


def cmd_vet(args, cfg):
    from .vetting import vet_run
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    results = vet_run(con, run, cfg)
    con.close()
    print("Vetted %d authors." % len(results))
    for r in sorted(results, key=lambda x: -x["fit_score"]):
        mark = " [EXCLUDED]" if r["excluded"] else ""
        print("  %-22s %-8s fit=%3d %s%s" % (
            r["handle"], r["platform"], r["fit_score"], r["stance"], mark))
    return 0


def cmd_contacts(args, cfg):
    from .contacts import enrich_run
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    rows = enrich_run(con, run, cfg)
    con.close()
    print("Enriched %d contacts (public business channels only)." % len(rows))
    for r in rows:
        print("  %-22s %s (%s)" % (r["handle"], r["value"], r["confidence"]))
    return 0


def cmd_excel(args, cfg):
    from .excelout import build_workbook
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    out = _safe_out_path(args.out, args.allow_outside)
    try:
        build_workbook(con, run, cfg, out)
    except RuntimeError as exc:
        print(exc)
        con.close()
        return 1
    con.close()
    print("Workbook written: %s" % out)
    print(DISCLAIMER)
    return 0


def cmd_run(args, cfg):
    rc = cmd_collect(args, cfg)
    if rc != 0:
        return rc
    for step in (cmd_narratives, cmd_vet, cmd_contacts):
        rc = step(args, cfg)
        if rc != 0:
            return rc
    return cmd_excel(args, cfg)

def cmd_diff(args, cfg):
    from .diffing import diff_runs
    con = _connect(args.db)
    runs = [r["id"] for r in con.execute(
        "SELECT id FROM runs ORDER BY id DESC LIMIT 2")]
    if len(runs) < 2 and not (args.a and args.b):
        con.close()
        raise SystemExit("need at least two runs to diff (or pass --a and"
                         " --b)")
    a = args.a or runs[1]
    b = args.b or runs[0]
    result = diff_runs(con, a, b)
    con.close()
    print("Diff run %d -> %d" % (a, b))
    print("New influencers: %s" % (", ".join(result["new"]) or "none"))
    print("Dropped: %s" % (", ".join(result["dropped"]) or "none"))
    if result["risk_changed"]:
        print("Risk changes:")
        for ch in result["risk_changed"]:
            print("  %s (%s): +%s / -%s" % (
                ch["handle"], ch["platform"], ch["added"], ch["removed"]))
    else:
        print("Risk changes: none")
    return 0


def cmd_templates(args, cfg):
    from .templates import render, list_templates, TemplateError
    if args.list:
        print("Available languages: %s" % ", ".join(list_templates()))
        return 0
    try:
        text = render(args.lang, args.handle, cfg["client"]["sponsor_line"],
                      args.agency or "Our agency", args.sender or "Campaign"
                      " team")
    except TemplateError as exc:
        print("Template error: %s" % exc)
        return 1
    banner = ("=" * 70 + "\nDRAFT ONLY - a human must review and send this"
              " message manually.\nInfluencer Radar never sends messages"
              " automatically.\n" + "=" * 70 + "\n")
    if args.out:
        out = _safe_out_path(args.out, args.allow_outside)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(banner + text)
        print("Draft written: %s" % out)
    else:
        print(banner + text)
    return 0


def cmd_report(args, cfg):
    from .diffing import one_page_report
    con = _connect(args.db)
    run = args.run or _latest_run(con)
    handle = args.handle.lstrip("@")
    text = one_page_report(con, run, handle)
    con.close()
    if text is None:
        print("No influencer %r in run %d" % (handle, run))
        return 1
    if args.out:
        out = _safe_out_path(args.out, args.allow_outside)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("Report written: %s" % out)
    else:
        print(text)
    return 0


def cmd_delete_person(args, cfg):
    con = _connect(args.db)
    try:
        counts = db.delete_person(con, args.handle)
    except ValueError as exc:
        print(exc)
        con.close()
        return 1
    con.close()
    total = sum(v for k, v in counts.items())
    print("Deleted all personal data for %r (%d rows): %s" % (
        args.handle, total, json.dumps(counts)))
    print("A deletion record was written to deletion_log as required by"
          " the DPDP-aligned process.")
    return 0


def cmd_retention(args, cfg):
    con = _connect(args.db)
    days = cfg["privacy"]["data_retention_days"]
    counts = db.purge_old(con, days)
    con.close()
    print("Retention purge (older than %d days): %s" % (days, counts))
    return 0


def cmd_demo(args, cfg):
    from .demo import run_demo
    out_dir = args.out or "demo-output"
    if os.path.isabs(out_dir) and not args.allow_outside:
        _safe_out_path(os.path.join(out_dir, "x.xlsx"))
    db_path = os.path.join(out_dir, "demo.db") if out_dir else "demo.db"
    summary = run_demo(db_path, out_dir)
    print("Demo run complete (all data synthetic and fictional).")
    print("  Database : %s" % summary["db"])
    print("  Workbook : %s" % summary["workbook"])
    print("  Digest   : %s" % summary["digest"])
    print("  Vetted %d creators; excluded: %s" % (
        summary["vetted"], ", ".join(summary["excluded"]) or "none"))
    print("  Claims: %d total, verified: %s, rumor-shaped: %s" % (
        summary["claims"], ", ".join(summary["verified_claims"]) or "none",
        ", ".join(summary["rumor_claims"]) or "none"))
    return 0


def cmd_selfcheck(args, cfg):
    from .selfcheck import run_selfcheck
    ok, lines = run_selfcheck(cfg, args.db)
    for line in lines:
        print(line)
    print("\nSELF-CHECK %s" % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


def build_parser():
    p = argparse.ArgumentParser(
        prog="radar", description="Influencer Radar - public-data, "
        "read-only influencer discovery, vetting and campaign workflow. "
        "Version %s" % __version__)
    p.add_argument("--db", default=DEFAULT_DB, help="SQLite path"
                   " (default: %(default)s)")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="config.yaml"
                   " path (default: %(default)s)")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="check which platforms agent-reach can"
                   " read; reports the active backend")
    c = sub.add_parser("collect", help="collect public posts (read-only)")
    c.add_argument("--dry-run", action="store_true", help="show planned"
                   " queries without executing anything")
    n = sub.add_parser("narratives", help="cluster posts into claims with"
                       " statuses")
    n.add_argument("--run", type=int, default=None)
    d = sub.add_parser("digest", help="write the weekly narrative digest")
    d.add_argument("--out", default="weekly-digest.md")
    d.add_argument("--run", type=int, default=None)
    d.add_argument("--allow-outside", action="store_true")
    v = sub.add_parser("vet", help="score influencers for this run")
    v.add_argument("--run", type=int, default=None)
    ct = sub.add_parser("contacts", help="enrich public business contacts")
    ct.add_argument("--run", type=int, default=None)
    e = sub.add_parser("excel", help="build the six-sheet workbook")
    e.add_argument("--out", default="influencer-radar.xlsx")
    e.add_argument("--run", type=int, default=None)
    e.add_argument("--allow-outside", action="store_true")
    full = sub.add_parser("run", help="full pipeline: collect -> "
                      "narratives -> vet -> contacts -> excel")
    full.add_argument("--dry-run", action="store_true", help="plan only,"
                      " collect nothing")
    full.add_argument("--out", default="influencer-radar.xlsx")
    full.add_argument("--run", type=int, default=None)
    full.add_argument("--allow-outside", action="store_true")
    df = sub.add_parser("diff", help="diff the two most recent runs")
    df.add_argument("--a", type=int, default=None)
    df.add_argument("--b", type=int, default=None)
    t = sub.add_parser("templates", help="render an outreach draft")
    t.add_argument("--lang", default="en")
    t.add_argument("--handle", default="@creator")
    t.add_argument("--agency", default=None)
    t.add_argument("--sender", default=None)
    t.add_argument("--out", default=None)
    t.add_argument("--list", action="store_true")
    t.add_argument("--allow-outside", action="store_true")
    rp = sub.add_parser("report", help="one-page vetting report")
    rp.add_argument("--handle", required=True)
    rp.add_argument("--run", type=int, default=None)
    rp.add_argument("--out", default=None)
    rp.add_argument("--allow-outside", action="store_true")
    dp = sub.add_parser("delete-person", help="delete every stored row "
                        "about a handle (DPDP-aligned)")
    dp.add_argument("handle")
    r = sub.add_parser("retention", help="purge data older than"
                       " data_retention_days")
    dm = sub.add_parser("demo", help="full synthetic demo run (no network)")
    dm.add_argument("--out", default="demo-output")
    dm.add_argument("--allow-outside", action="store_true")
    sub.add_parser("selfcheck", help="offline engine invariants + demo"
                   " pipeline integration check")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    if args.cmd == "demo":
        cfg = None  # demo builds its own fictional config
        return cmd_demo(args, cfg)
    if args.cmd == "delete-person":
        cfg = _load_config(args.config)
        return cmd_delete_person(args, cfg)
    cfg = _load_config(args.config)
    handler = {"doctor": cmd_doctor, "collect": cmd_collect,
               "narratives": cmd_narratives, "digest": cmd_digest,
               "vet": cmd_vet, "contacts": cmd_contacts,
               "excel": cmd_excel, "run": cmd_run, "diff": cmd_diff,
               "templates": cmd_templates, "report": cmd_report,
               "retention": cmd_retention, "selfcheck": cmd_selfcheck,
               }[args.cmd]
    return handler(args, cfg)
