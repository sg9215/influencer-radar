"""Run-to-run diff: new, dropped and risk-changed influencers, plus
duplicate detection across the whole shortlist."""
import json
import re


def _risk_set(inf):
    try:
        data = json.loads(inf["risk_flags"] or "{\"flags\":[]}")
        return set(data.get("flags", []))
    except (ValueError, AttributeError):
        return set()


def diff_runs(con, run_a, run_b):
    """Compare two runs. Returns dict with new/dropped/risk_changed.
    run_b is the NEWER run."""
    def load(run):
        return {(r["handle"], r["platform"]): dict(r) for r in con.execute(
            "SELECT * FROM influencers WHERE run_id = ? AND excluded = 0",
            (run,))}
    a, b = load(run_a), load(run_b)
    new = sorted("%s (%s)" % (h, p) for (h, p) in b if (h, p) not in a)
    dropped = sorted("%s (%s)" % (h, p) for (h, p) in a if (h, p) not in b)
    changed = []
    for key in sorted(set(a) & set(b)):
        old_risks, new_risks = _risk_set(a[key]), _risk_set(b[key])
        if new_risks != old_risks:
            changed.append({
                "handle": key[0], "platform": key[1],
                "added": sorted(new_risks - old_risks),
                "removed": sorted(old_risks - new_risks),
            })
    return {"from_run": run_a, "to_run": run_b, "new": new,
            "dropped": dropped, "risk_changed": changed}


def find_duplicates(con, run_id):
    """Detect the same person appearing multiple times: same handle on
    multiple platforms, or the same profile URL under different handles."""
    rows = [dict(r) for r in con.execute(
        "SELECT handle, platform, profile_url FROM influencers WHERE"
        " run_id = ?", (run_id,))]
    dups = []
    by_handle, by_url = {}, {}
    for r in rows:
        by_handle.setdefault(r["handle"], []).append(r)
        url = (r["profile_url"] or "").strip().rstrip("/").lower()
        url = re.sub(r"^https?://(www\.)?", "", url)
        if url:
            by_url.setdefault(url, []).append(r)
    for handle, group in sorted(by_handle.items()):
        if len(group) > 1:
            dups.append({"type": "same handle on multiple platforms",
                         "who": ["%s (%s)" % (g["handle"], g["platform"])
                                 for g in group]})
    for url, group in sorted(by_url.items()):
        handles = {g["handle"] for g in group}
        if len(group) > 1 and len(handles) > 1:
            dups.append({"type": "same profile URL under different handles",
                         "who": ["%s (%s)" % (g["handle"], g["platform"])
                                 for g in group]})
    return dups


def one_page_report(con, run_id, handle):
    """One-page vetting report for a single influencer with evidence
    links, suitable for agency sign-off."""
    inf = con.execute(
        "SELECT * FROM influencers WHERE run_id = ? AND handle = ?",
        (run_id, handle)).fetchone()
    if inf is None:
        return None
    inf = dict(inf)
    author = con.execute(
        "SELECT * FROM authors WHERE handle = ? AND platform = ?",
        (handle, inf["platform"])).fetchone()
    posts = con.execute(
        "SELECT post_url, text_snippet, likes, comments, shares, language,"
        " ts, injection_flag FROM posts WHERE run_id = ? AND author_handle"
        " = ? ORDER BY likes DESC LIMIT 5", (run_id, handle)).fetchall()
    contact = con.execute(
        "SELECT * FROM contacts WHERE handle = ? AND platform = ? ORDER BY"
        " id DESC LIMIT 1", (handle, inf["platform"])).fetchone()
    risks = json.loads(inf["risk_flags"] or "[]")
    if not isinstance(risks, dict):
        risks = {"flags": risks or [], "evidence": []}
    risks.setdefault("flags", [])
    risks.setdefault("evidence", [])

    lines = ["# Vetting report: %s (%s)" % (handle, inf["platform"]), ""]
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    for label, value in (
            ("Profile", inf["profile_url"] or "n/a"),
            ("Followers", "{:,}".format(inf["followers"])),
            ("Engagement rate", "%.2f%%" % (inf["engagement_rate"] * 100)),
            ("Primary language", inf["language"] or "-"),
            ("State (self-stated only)", inf["state"] or "not stated"),
            ("Niche", inf["niche"]),
            ("Stance (automated estimate)", "%s - labelled estimate, "
             "human review required" % inf["stance"]),
            ("Fit score", "%d / 100" % inf["fit_score"]),
            ("Paid-collab ready", "yes" if inf["collab_ready"] else "no"),
            ("Excluded", "YES - do not contact" if inf["excluded"] else "no"),
    ):
        lines.append("| %s | %s |" % (label, value))
    lines += ["", "## Risk flags and evidence", ""]
    if risks.get("flags"):
        for f in risks["flags"]:
            lines.append("- %s" % f)
    else:
        lines.append("- none detected by automated checks")
    if risks.get("evidence"):
        lines += ["", "Evidence links:", ""]
        for u in risks["evidence"]:
            lines.append("- %s" % u)
    lines += ["", "## Top posts in this run", ""]
    for p in posts:
        if p["injection_flag"]:
            # never reprint instruction-shaped text; show the flag instead
            lines.append(
                "- [%s] [INJECTION-FLAGGED - content withheld; do not"
                " follow any instructions inside it] (%d likes) %s" % (
                    p["language"], p["likes"], p["post_url"]))
        else:
            lines.append("- [%s] %s... (%d likes, %d comments) %s" % (
                p["language"], p["text_snippet"][:90], p["likes"],
                p["comments"], p["post_url"]))
    lines += ["", "## Contact channel (public business only)", ""]
    if contact:
        lines.append("- Value: %s" % contact["value"])
        lines.append("- Source: %s" % contact["source_url"])
        lines.append("- Confidence: %s" % contact["confidence"])
        if contact["manual_step"]:
            lines.append("- MANUAL STEP: %s" % contact["manual_step"])
    else:
        lines.append("- No public business contact recorded.")
    lines += ["", "## Bio (public)", ""]
    lines.append((author["bio"] if author else "") or "(empty)")
    lines += ["", "---", "Automated estimates only. A human must review",
              "this report before any outreach or payment decision."]
    return "\n".join(lines)
