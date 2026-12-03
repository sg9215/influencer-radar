"""Influencer discovery, vetting and scoring.

Every estimate produced here is labelled as an automated estimate.
Brand-safety flags always carry evidence (post URL or the bio excerpt).
Accounts that look like minors, or carry hate/abuse, repeated
misinformation or impersonation/parody signals, are auto-excluded.

The fit score formula is documented in references/fit-score.md and the
README; weights come from config (scoring.weights, must sum to 100).
"""
import datetime
import json
import math
import re

from . import db
from .narratives import bio_states, looks_like_rumor

NICHE_KEYWORDS = {
    "politics": ["politics", "political", "policy", "election", "lok sabha",
                 "vidhan", "karyakarta", "activist", "neta"],
    "news-media": ["journalist", "reporter", "news", "media", "editor",
                   "bureau"],
    "devotional": ["bhakti", "devotional", "spiritual", "guru", "mandir",
                   "sanatan", "bhajan"],
    "entertainment": ["actor", "comedian", "entertainment", "filmmaker",
                      "music", "singer", "dancer", "memes"],
    "sports": ["cricket", "sports", "football", "athlete", "fitness"],
    "tech": ["tech", "technology", "coding", "developer", "startup", "ai"],
    "education": ["education", "teacher", "educator", "upsc", "coaching",
                  "exam"],
    "lifestyle": ["lifestyle", "fashion", "travel", "food", "beauty"],
    "business": ["business", "entrepreneur", "founder", "investor", "finance"],
}

STANCE_POSITIVE = set("""good great excellent welcome praise support
impressive benefit proud achievement success historic laud commend best
development progress visionary strong leadership""".split())

STANCE_NEGATIVE = set("""bad worst terrible failure failed scam corrupt
protest angry outrage hate opposed oppose fraud cheating disappointing
bhagoda gaddar""".split())

# Abuse / harassment markers. Deliberately NON-exhaustive; agencies should
# extend this list for their market. Matches => flag + evidence, never a
# public accusation.
ABUSE_MARKERS = [
    r"\bstupid\b", r"\bidiot(s)?\b", r"\bmoron(s)?\b", r"\blosers?\b",
    r"\btraitors?\b", r"\bgaddar\b", r"\bchutiya\b", r"\bharami\b",
    r"\bkutte?\b", r"\bgo to hell\b", r"\bshould die\b", r"\bhate (you|them|him|her)\b",
    r"\banti-national\b",
]

MINOR_MARKERS = [
    r"\bclass[- ]?(10|12|x|xii)\b", r"\bhigh school(er)?\b", r"\bschool student\b",
    r"\bteen(ager)?\b", r"\baged?\s+(1[0-7])\b", r"\bi'?m (1[0-7])\b",
    r"\b(1[0-7]) years? old\b", r"\bminor\b",
]

IMPERSONATION_MARKERS = [
    r"\bparody\b", r"\bfan (account|page)\b", r"\bsatire\b",
    r"\bnot (the )?(official|real|affiliated)\b", r"\bfake (account|page)\b",
    r"\bimpersonat",
]

COLLAB_MARKERS = [
    r"\bcollab(s|oration)?s?\b", r"\bbusiness (inquir|enquir)ies\b",
    r"\bpaid partnership", r"\bfor promotions?\b", r"\bdm for\b",
    r"\bwork with me\b", r"\bmanagement\b", r"\bagency\b", r"\bcontact[: ]",
    r"@[a-z0-9._%+-]+@[a-z0-9.-]",  # email in bio handled separately
]


def _matches(text, patterns):
    low = (text or "").lower()
    for pat in patterns:
        if re.search(pat, low):
            return pat
    return None


def detect_niche(bio):
    low = (bio or "").lower()
    best, best_hits = "general", 0
    for niche, words in NICHE_KEYWORDS.items():
        hits = sum(1 for w in words if w in low)
        if hits > best_hits:
            best, best_hits = niche, hits
    return best


def estimate_stance(posts, client_terms):
    """Lexicon stance estimate over the author's posts. Returns one of
    supportive / neutral / critical / mixed. Label: automated estimate."""
    pos = neg = 0
    terms = [t.lower() for t in client_terms if t]
    for p in posts:
        low = p["text_snippet"].lower()
        if not any(t in low for t in terms):
            continue
        words = set(re.findall(r"[a-zA-Z']+", low))
        pos += len(words & STANCE_POSITIVE)
        neg += len(words & STANCE_NEGATIVE)
    if pos and neg and abs(pos - neg) <= 1:
        return "mixed"
    if pos > neg:
        return "supportive"
    if neg > pos:
        return "critical"
    return "neutral"


def engagement_metrics(posts, followers):
    followers = max(followers, 1)
    rates = [max(0, p["likes"] + p["comments"] + p["shares"]) / followers
             for p in posts]
    return (sum(rates) / len(rates)) if rates else 0.0


def posting_consistency(posts, window_days):
    days = {p["ts"][:10] for p in posts if p["ts"]}
    if not days or window_days <= 0:
        return 0.0
    return min(1.0, len(days) / float(window_days))


def bot_like_signals(posts):
    """Post-frequency and duplicate-text signals. Returns list of flags."""
    flags = []
    if len(posts) >= 10:
        days = {p["ts"][:10] for p in posts if p["ts"]} or {""}
        per_day = len(posts) / len(days)
        if per_day > 20:
            flags.append("high-frequency posting (%.0f/day)" % per_day)
    texts = [p["text_snippet"] for p in posts]
    if len(texts) >= 5:
        uniq = len(set(t.strip().lower() for t in texts))
        if uniq / len(texts) < 0.4:
            flags.append("near-identical repeated texts (%d/%d unique)"
                         % (uniq, len(texts)))
    return flags


def authenticity_flags(posts, followers, engagement_rate, band):
    lo, hi = band
    flags = []
    if followers >= 100000 and engagement_rate > hi:
        flags.append("engagement rate %.1f%% above plausible band for "
                     "follower count" % (engagement_rate * 100))
    if followers >= 10000 and engagement_rate < lo:
        flags.append("engagement rate %.2f%% far below follower count "
                     "(possible bought followers)" % (engagement_rate * 100))
    flags.extend(bot_like_signals(posts))
    return flags


def brand_safety(posts, bio):
    """Returns (flags, evidence_urls, exclude). Evidence links point at the
    exact posts/bio that triggered each flag."""
    flags, evidence = [], []
    for p in posts:
        low = p["text_snippet"].lower()
        hit = _matches(low, ABUSE_MARKERS)
        if hit:
            flags.append("abuse/harassment language")
            evidence.append(p["post_url"])
            break
    rumor_hits = sum(1 for p in posts if looks_like_rumor(p["text_snippet"]))
    if rumor_hits >= 3:
        flags.append("repeated misinformation-pattern posts (%d)" % rumor_hits)
        evidence.extend([p["post_url"] for p in posts
                         if looks_like_rumor(p["text_snippet"])][:3])
    imp = _matches(bio, IMPERSONATION_MARKERS)
    if imp:
        flags.append("impersonation/parody account signals (bio)")
    minor = _matches(bio, MINOR_MARKERS)
    if minor:
        flags.append("possible minor - AUTO-EXCLUDED")
    exclude = bool(minor or flags)
    return flags, evidence, exclude


# ------------------------------------------------------------------ scoring
def _clamp01(x):
    return max(0.0, min(1.0, x))


def component_scores(author, posts, cfg, client_terms, flags):
    coll = cfg["collection"]
    band = cfg["scoring"]["engagement_rate_band"]
    relevance_base = sum(
        1 for p in posts
        if any(t.lower() in p["text_snippet"].lower() for t in client_terms
               if t)) / max(len(posts), 1)
    eng = engagement_metrics(posts, author["followers"])
    consistency = posting_consistency(posts, coll["time_window_days"])
    followers = _clamp01(math.log10(max(author["followers"], 1)) / 6.0)
    languages = set(cfg["languages"])
    primary = max(((p["language"], 0) for p in posts),
                  key=lambda kv: [p["language"] for p in posts].count(kv[0]),
                  default=("en", 0))[0]
    language = 1.0 if primary in languages else 0.5
    auth_pen = min(1.0, 0.25 * len(authenticity_flags(
        posts, author["followers"], eng, band)))
    authenticity = 1.0 - auth_pen
    if flags:  # brand-safety exclusion zeroes everything
        return {"relevance": 0, "engagement": 0, "consistency": 0,
                "followers": 0, "language": 0, "authenticity": 0,
                "collab": 0}, eng, primary, True
    bio = author["bio"] or ""
    collab = 1.0 if _matches(bio, COLLAB_MARKERS) else 0.5
    return {
        "relevance": _clamp01(relevance_base),
        "engagement": _clamp01((eng - band[0]) / max(band[1] - band[0], 1e-9)),
        "consistency": _clamp01(consistency),
        "followers": followers,
        "language": language,
        "authenticity": authenticity,
        "collab": collab,
    }, eng, primary, False


def fit_score(components, weights):
    total = sum(weights[k] * v for k, v in components.items())
    return int(round(_clamp01(total / 100.0) * 100))


def vet_run(con, run_id, cfg):
    """Score every author who posted in this run. Persists to the
    influencers table and returns the scored list."""
    from .config import all_search_terms
    terms = all_search_terms(cfg) or [cfg["client"]["name"]]
    weights = cfg["scoring"]["weights"]
    min_followers = cfg["collection"]["min_followers"]
    authors = {r["handle"]: dict(r) for r in con.execute(
        "SELECT DISTINCT a.* FROM authors a JOIN posts p ON p.author_handle"
        " = a.handle AND p.run_id = ?", (run_id,))}
    results = []
    for handle, author in sorted(authors.items()):
        posts = [dict(r) for r in con.execute(
            "SELECT * FROM posts WHERE run_id = ? AND author_handle = ?",
            (run_id, handle))]
        if author["followers"] < min_followers:
            continue
        flags, evidence, exclude = brand_safety(posts, author["bio"])
        comps, eng, primary, excluded = component_scores(
            author, posts, cfg, terms, flags)
        score = 0 if excluded else fit_score(comps, weights)
        auth_flags = authenticity_flags(
            posts, author["followers"], eng,
            cfg["scoring"]["engagement_rate_band"])
        stance = estimate_stance(posts, terms)
        niche = detect_niche(author["bio"])
        states = sorted(bio_states(author["bio"]))
        state = states[0] if states else ""
        risk = flags + auth_flags
        con.execute(
            "INSERT OR REPLACE INTO influencers(run_id, handle, platform,"
            " profile_url, followers, engagement_rate, language, state,"
            " niche, stance, stance_label, relevance, consistency,"
            " fit_score, risk_flags, collab_ready, excluded)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, handle, author["platform"], author["profile_url"],
             author["followers"], round(eng, 5), primary, state, niche,
             stance, "automated estimate", round(comps["relevance"], 3),
             round(comps["consistency"], 3), score,
             json.dumps({"flags": risk, "evidence": evidence[:5]}),
             1 if _matches(author["bio"], COLLAB_MARKERS) else 0,
             1 if excluded else 0))
        results.append({"handle": handle, "platform": author["platform"],
                        "followers": author["followers"], "state": state,
                        "language": primary, "niche": niche, "stance": stance,
                        "fit_score": score, "risk_flags": risk,
                        "evidence": evidence[:5], "excluded": excluded,
                        "engagement_rate": eng})
    con.commit()
    return results
