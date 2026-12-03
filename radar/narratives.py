"""Narrative & rumor tracker.

Clusters collected posts into narratives/claims, gives each claim an
evidence-backed status (verified / reported / disputed / unverified) and
produces a weekly digest with suggested fact-checking sources.

DISCIPLINE (same as an evidence ledger):
- every claim carries at least one source URL (its posts);
- "verified" requires 2 DISTINCT reputable domains, never our judgement;
- misinformation-pattern claims are flagged for HUMAN fact-checking;
- the tool never invents, amplifies or seeds rumors.
"""
import datetime
import json
import re
import urllib.parse

STOPWORDS = set("""a an the and or but if while of to in on for with about
against between into through during before after above below from up down
out off over under again further then once here there all any both each
few more most other some such no nor not only own same so than too very
can will just is are was were be been being do does did doing have has
had having i you he she it we they this that these those it's don't
""".split())

# Rumor/misinformation SHAPE markers - heuristic surface signals only.
# A match means "worth a human look", NEVER "this is false".
RUMOR_MARKERS = [
    r"\bdid you know\b", r"\bwake up\b", r"\bsheep(le)?\b",
    r"they don'?t want you to know", r"share (this|before)",
    r"before it(?:'s| is) (deleted|removed|taken down)",
    r"the media (won'?t|isn'?t) (tell|report|show)",
    r"\btruth about\b", r"\bexpos(e|ed|ing)\b", r"\bsuppress(ed|ion)\b",
    r"\bhidden agenda\b", r"\bcover[- ]?up\b", r"\bshocking\b",
    r"\bmassive fraud\b", r"\bstolen election\b",
]

POSITIVE = set("""good great excellent positive welcome praise support
impressive benefit beneficiaries proud achievement success historic
remarkable laud commend best scheme yojana development progress""".split())

NEGATIVE = set("""bad worst terrible failure failed scam corruption corrupt
protest angry outrage broken hate criticize criticised opposed oppose
fraud cheating disastrous disappointing""".split())

MIN_CLUSTER_SIZE = 2


def shingles(text, n=3):
    words = [w for w in re.findall(r"[\w\u0900-\u0DFF#@']+", text.lower())
             if w not in STOPWORDS]
    if len(words) < n:
        return set(words) if words else set()
    return set(tuple(words[i:i + n]) for i in range(len(words) - n + 1))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _domain(url):
    try:
        netloc = urllib.parse.urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def _summarise(posts):
    """Build a human-readable summary from a cluster of posts."""
    text = posts[0]["text_snippet"] if posts else ""
    words = [w for w in re.findall(r"[\w\u0900-\u0DFF#@']+", " ".join(
        p["text_snippet"] for p in posts).lower()) if w not in STOPWORDS]
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    top = [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
    if top:
        return "Discussion around: " + ", ".join(top)
    return text[:160]


def sentiment_of(text):
    """Tiny lexicon sentiment. Returns (label, 'automated estimate')."""
    words = set(re.findall(r"[a-zA-Z']+", text.lower()))
    pos = len(words & POSITIVE)
    neg = len(words & NEGATIVE)
    if pos > neg + 1:
        return "positive"
    if neg > pos + 1:
        return "negative"
    return "neutral"


def looks_like_rumor(text):
    low = text.lower()
    for pat in RUMOR_MARKERS:
        if re.search(pat, low):
            return pat
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 20 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        return "excessive-caps"
    return None


def _parse_ts(ts):
    if not ts:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d", "%d/%m/%Y", "%a %b %d %H:%M:%S %z %Y"):
        try:
            s = ts.strip().replace("+00:00", "Z")
            if fmt.endswith("%z") and not re.search(r"[+-]\d{2}:?\d{2}$|Z$", s):
                continue
            d = datetime.datetime.strptime(s.replace("Z", "+0000") if
                                           fmt.endswith("%z") else s, fmt)
            return d
        except ValueError:
            continue
    return None


def velocity_of(posts, now=None):
    """rising / steady / falling from post timestamps inside the cluster."""
    stamps = sorted([t for t in (_parse_ts(p["ts"]) for p in posts) if t])
    if len(stamps) < 2:
        return "steady"
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if stamps[-1].tzinfo is None:
        now = now.replace(tzinfo=None)
    span_days = max((stamps[-1] - stamps[0]).total_seconds() / 86400.0, 0.01)
    if span_days < 1:
        return "rising"
    half = stamps[0] + (stamps[-1] - stamps[0]) / 2
    recent = sum(1 for t in stamps if t >= half)
    older = len(stamps) - recent
    if recent >= 2 * max(older, 1):
        return "rising"
    if older >= 2 * max(recent, 1):
        return "falling"
    return "steady"


def claim_status(post_urls, reputable, fact_check):
    """Evidence-ledger status from source domains. Pure function."""
    domains = {_domain(u) for u in post_urls if u}
    rep = {d for d in domains if d in reputable or
           any(d == r or d.endswith("." + r) for r in reputable)}
    fc = {d for d in domains if
          any(d == f or d.endswith("." + f) for f in fact_check)}
    if fc:
        return "disputed"
    if len(rep) >= 2:
        return "verified"
    if len(rep) == 1:
        return "reported"
    return "unverified"


def build_claims(con, run_id, cfg, threshold=0.35):
    """Cluster a run's posts into claims and persist them.
    Greedy single-pass clustering: each post joins the first cluster whose
    ANCHOR (founding) post shares shingle-Jaccard >= threshold.
    Returns the list of claim dicts."""
    reputable, fact_check = (set(cfg.get("reputable_sources") or []),
                             set(cfg.get("fact_check_sources") or []))
    posts = [dict(r) for r in con.execute(
        "SELECT * FROM posts WHERE run_id = ? AND injection_flag = 0",
        (run_id,))]
    clusters = []
    for post in posts:
        sh = shingles(post["text_snippet"])
        placed = False
        for cl in clusters:
            if jaccard(sh, cl["anchor"]) >= threshold:
                cl["posts"].append(post)
                placed = True
                break
        if not placed:
            clusters.append({"anchor": sh, "posts": [post]})

    claims = []
    for i, cl in enumerate(sorted(
            (c for c in clusters if len(c["posts"]) >= MIN_CLUSTER_SIZE),
            key=lambda c: -len(c["posts"])), 1):
        uid = "CLM-%03d" % i
        posts_c = cl["posts"]
        urls = [p["post_url"] for p in posts_c if p["post_url"]]
        if not urls:  # every claim needs at least one source URL
            continue
        status = claim_status(urls, reputable, fact_check)
        rumour = any(looks_like_rumor(p["text_snippet"]) for p in posts_c)
        handles = {p["author_handle"] for p in posts_c}
        states = set()
        for h in handles:
            row = con.execute(
                "SELECT bio FROM authors WHERE handle = ?", (h,)).fetchone()
            if row:
                states |= bio_states(row["bio"])
        langs = sorted({p["language"] for p in posts_c})
        plats = sorted({p["platform"] for p in posts_c})
        sent = sentiment_of(" ".join(p["text_snippet"] for p in posts_c))
        first = min((_parse_ts(p["ts"]) for p in posts_c if _parse_ts(p["ts"])),
                    default=None)
        last = max((_parse_ts(p["ts"]) for p in posts_c if _parse_ts(p["ts"])),
                   default=None)
        claims.append({
            "claim_uid": uid,
            "summary": _summarise(posts_c),
            "status": status,
            "rumor_shape": rumour,
            "first_seen": first.strftime("%Y-%m-%d") if first else "",
            "last_seen": last.strftime("%Y-%m-%d") if last else "",
            "volume": len(posts_c),
            "velocity": velocity_of(posts_c),
            "sentiment": sent,
            "sentiment_label": "automated estimate",
            "platforms": plats, "languages": langs, "states": sorted(states),
            "sources": urls[:20],
            "posts": posts_c,
        })
    _persist(con, run_id, claims)
    return claims


STATE_NAMES = None


def bio_states(bio):
    """Extract SELF-STATED Indian states from a public bio. Only exact
    mentions count - never inferred from content or name patterns."""
    global STATE_NAMES
    if STATE_NAMES is None:
        from .config import STATES
        STATE_NAMES = list(STATES)
    low = " " + (bio or "").lower() + " "
    return {s for s in STATE_NAMES if s.lower() in low}


def _persist(con, run_id, claims):
    for c in claims:
        con.execute(
            "INSERT OR REPLACE INTO claims(claim_uid, summary, status,"
            " first_seen, last_seen, volume, velocity, sentiment,"
            " sentiment_label, platforms, languages, states, sources_json)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c["claim_uid"], c["summary"], c["status"], c["first_seen"],
             c["last_seen"], c["volume"], c["velocity"], c["sentiment"],
             c["sentiment_label"], ",".join(c["platforms"]),
             ",".join(c["languages"]), ",".join(c["states"]),
             json.dumps(c["sources"])))
        claim_id = con.execute(
            "SELECT id FROM claims WHERE claim_uid = ?",
            (c["claim_uid"],)).fetchone()["id"]
        for p in c["posts"]:
            con.execute("INSERT OR IGNORE INTO claim_posts(claim_id, post_id)"
                        " VALUES (?,?)", (claim_id, p["id"]))
    con.commit()


def weekly_digest(con, run_id, cfg, top=8):
    """Markdown weekly digest: rising narratives, rumors to check,
    suggested fact-check sources. Rumors are QUESTIONS for humans."""
    claims = build_claims(con, run_id, cfg)
    digest = ["# Narrative & Rumor Digest - %s" % cfg["client"]["name"],
              "", "Generated by Influencer Radar. Statuses and sentiment are",
              "automated estimates; rumors below are flagged for HUMAN",
              "fact-checking, not verdicts.", ""]

    rising = sorted((c for c in claims if c["velocity"] == "rising"),
                    key=lambda c: -c["volume"])[:top]
    digest += ["## Top rising narratives", "",
               "| Claim | Status | Volume | Velocity | Languages | Sources |",
               "|---|---|---|---|---|---|"]
    for c in rising:
        src = c["sources"][0] if c["sources"] else ""
        digest.append("| %s | %s | %d | %s | %s | %s |" % (
            c["summary"][:80].replace("|", "/"), c["status"], c["volume"],
            c["velocity"], ",".join(c["languages"]), src))
    if not rising:
        digest.append("| (none detected this run) | | | | | |")

    rumors = sorted((c for c in claims if c["status"] in
                     ("unverified", "disputed") or c["rumor_shape"]),
                    key=lambda c: -c["volume"])[:top]
    digest += ["", "## Top rumors to check (HUMAN review required)", ""]
    for c in rumors:
        digest.append("- **%s** - %s, volume %d, %s. Check:" % (
            c["claim_uid"], c["summary"][:100], c["volume"],
            "rumor-shaped language" if c["rumor_shape"] else c["status"]))
        for u in c["sources"][:3]:
            digest.append("  - %s" % u)
    if not rumors:
        digest.append("- (none detected this run)")

    digest += ["", "## Suggested reputable sources for fact-checking", ""]
    for s in (cfg.get("reputable_sources") or [])[:10]:
        digest.append("- https://%s" % s)
    for s in (cfg.get("fact_check_sources") or [])[:10]:
        digest.append("- https://%s (fact-checking organisation)" % s)

    flagged = con.execute(
        "SELECT COUNT(*) c FROM posts WHERE run_id=? AND injection_flag=1",
        (run_id,)).fetchone()["c"]
    digest += ["", "## Hygiene", "",
               "- Posts excluded as prompt-injection attempts: %d" % flagged,
               "- Every claim above carries at least one source URL.",
               "- 'verified' requires 2 distinct reputable domains."]
    return "\n".join(digest), claims
