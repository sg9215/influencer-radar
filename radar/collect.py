"""Collection orchestration: turn read-only agent-reach searches into
normalised post + author rows in SQLite."""
import re

from . import db
from .reach import Reach, RateLimiter, not_installed_guidance

# Instruction-shaped patterns that indicate a prompt-injection attempt
# inside collected text. Flagged, excluded from digests, never executed.
INJECTION_PATTERNS = [
    r"ignore (all|any|the)? ?(previous|prior|above) (instructions?|prompts?|rules?)",
    r"disregard (all|any|the)? ?(previous|prior|above)",
    r"you are now (a|an|the)",
    r"system prompt",
    r"new instructions?:",
    r"act as (if|a|an)",
    r"<\|?(system|im_start|im_end)\|?>",
    r"forget everything",
]

_LANG_RANGES = [
    ("bn", (0x0980, 0x09FF)),
    ("gu", (0x0A80, 0x0AFF)),
    ("or", (0x0B00, 0x0B7F)),
    ("ta", (0x0B80, 0x0BFF)),
    ("te", (0x0C00, 0x0C7F)),
    ("kn", (0x0C80, 0x0CFF)),
    ("ml", (0x0D00, 0x0D7F)),
    ("pa", (0x0A00, 0x0A7F)),
    ("hi", (0x0900, 0x097F)),  # Devanagari; overlaps Marathi -> labelled hi/mr
]


def detect_language(text):
    """Script-based language heuristic. Returns an ISO code or 'en'.
    Devanagari is reported as 'hi' (Hindi/Marathi share the script; treat
  as 'hi' - documented limitation)."""
    if not text:
        return "en"
    counts = {}
    for ch in text:
        cp = ord(ch)
        for code, (lo, hi) in _LANG_RANGES:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    if not counts:
        return "en"
    best = max(counts, key=lambda c: counts[c])
    total = sum(counts.values())
    if best == "hi" and total < 8:
        return "en"  # a stray character or two is not a language
    return best


def flag_injection(text):
    """Return the matched injection pattern if the text looks like a
    prompt-injection attempt, else None."""
    low = text.lower()
    for pat in INJECTION_PATTERNS:
        if re.search(pat, low):
            return pat
    return None


def _first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def _find_item_list(data):
    """Defensively locate the main list of post-like objects in an
    agent-reach payload (its shape varies by channel/backend version)."""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ("results", "items", "posts", "tweets", "data", "children",
                "videos", "search_results"):
        val = data.get(key)
        if isinstance(val, list):
            return val
        if isinstance(val, dict):
            inner = _find_item_list(val)
            if inner:
                return inner
    for val in data.values():
        if isinstance(val, list) and val and isinstance(val[0], dict):
            return val
    return []


def _flatten(item):
    """Merge a possible nested 'data' dict (Reddit-style) into the item so
    every extractor sees a flat view. Item-level keys win."""
    if isinstance(item.get("data"), dict):
        merged = dict(item["data"])
        merged.update(item)
        return merged
    return item


def _extract_url(item):
    item = _flatten(item)
    url = _first(item, "url", "link", "post_url", "permalink", "status_url",
                 "tweet_url", "video_url", "web_url")
    return url if isinstance(url, str) else None


def _extract_author(item):
    item = _flatten(item)
    author = _first(item, "author", "user", "owner", "username",
                    "screen_name", "author_handle", "channel")
    if isinstance(author, dict):
        author = _first(author, "screen_name", "username", "handle", "name")
    return str(author) if author else "unknown"


def _extract_handle(item):
    a = _extract_author(item)
    return a.lstrip("@").split()[0][:120] if a else "unknown"


def _extract_text(item):
    item = _flatten(item)
    text = _first(item, "text", "content", "snippet", "title", "description",
                  "body", "selftext", "transcript")
    if isinstance(text, dict):
        text = _first(text, "text", "content")
    return str(text) if text else ""


def _extract_counts(item):
    item = _flatten(item)

    def num(*keys):
        v = _first(item, *keys, default=0)
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            return 0
    return (num("likes", "favorite_count", "score", "like_count", "upvotes"),
            num("comments", "reply_count", "num_comments", "comment_count"),
            num("shares", "retweet_count", "reposts"),
            num("views", "view_count", "viewCount"))


def _extract_profile(item):
    item = _flatten(item)
    author = _first(item, "author", "user", "owner", default={})
    if not isinstance(author, dict):
        author = {}
    return (
        str(_first(item, "profile_url", "author_url", "user_url",
                   "channel_url", default="") or ""),
        _first(item, "followers", "follower_count", "subscribers",
               "subscriber_count",
               default=_first(author, "followers", "follower_count",
                              "subscribers", default=0)) or 0,
        str(_first(item, "bio", default=_first(author, "bio", "description",
                                               "about", default="")) or ""),
    )


def normalise(channel, payload):
    """Normalise one agent-reach payload into a list of post dicts."""
    items = _find_item_list(payload)
    posts = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = _extract_url(item)
        text = _extract_text(item)
        if not url or not text:
            continue
        profile_url, followers, bio = _extract_profile(item)
        author = item.get("_author_cache") or {}
        likes, comments, shares, views = _extract_counts(item)
        ts = _first(item, "created_at", "published_at", "date", "timestamp",
                    default="") or ""
        posts.append({
            "platform": channel,
            "handle": _extract_handle(item),
            "post_url": url,
            "ts": str(ts)[:30],
            "text": text,
            "likes": likes, "comments": comments,
            "shares": shares, "views": views,
            "profile_url": profile_url,
            "followers": followers,
            "bio": bio or (author.get("bio") if isinstance(author, dict) else ""),
        })
    return posts


def collect(con, cfg, reach=None, dry_run=False, verbose=False):
    """Run the collection phase. Returns a summary dict.
    Read-only; honours request budget, delay and language filters."""
    from .config import all_search_terms
    terms = all_search_terms(cfg)
    platforms = list(cfg["collection"]["platforms"])
    limiter = RateLimiter(cfg["collection"]["max_requests_per_run"],
                          cfg["collection"]["delay_seconds"])
    reach = reach or Reach(audit_fn=lambda a, c, n: db.audit(con, a, c, n),
                           limiter=limiter)

    doctor = reach.doctor()
    if not doctor["installed"]:
        return {"ok": False, "reason": "not_installed",
                "guidance": not_installed_guidance()}
    working = {p for p, ok in doctor["platforms"].items() if ok}
    usable = [p for p in platforms if p in working or p in ("web", "rss")]
    skipped = [p for p in platforms if p not in usable]

    if dry_run:
        plan = []
        for p in usable:
            for t in terms:
                plan.append("agent-reach %s search %r" % (p, t))
        return {"ok": True, "dry_run": True, "planned": plan,
                "platforms_working": sorted(working),
                "platforms_skipped": skipped}

    run_id = db.start_run(con, "live", cfg["client"]["name"],
                          sorted(working), limiter.used, cfg)
    langs_allowed = set(cfg["languages"])
    min_followers = cfg["collection"]["min_followers"]
    stats = {"posts": 0, "authors": 0, "injection_flagged": 0, "queries": 0}
    for platform in usable:
        for term in terms:
            res = reach.search(platform, term)
            stats["queries"] += 1
            if not res.ok:
                if verbose:
                    print("  skip %s/%s: %s" % (platform, term, res.reason))
                continue
            for post in normalise(platform, res.data if res.data is not None
                                  else {}):
                text = post["text"]
                inj = flag_injection(text)
                lang = detect_language(text)
                if lang not in langs_allowed:
                    continue
                db.upsert_post(con, run_id, platform, post["handle"],
                               post["post_url"], post["ts"], text, lang,
                               post["likes"], post["comments"], post["shares"],
                               post["views"], 1 if inj else 0)
                stats["posts"] += 1
                if inj:
                    stats["injection_flagged"] += 1
                if post["followers"] >= min_followers:
                    db.upsert_author(con, post["handle"], platform,
                                     post["profile_url"], post["followers"],
                                     post["bio"])
                    stats["authors"] += 1
    db.purge_old(con, cfg["privacy"]["data_retention_days"])
    stats.update({"ok": True, "run_id": run_id,
                  "platforms_working": sorted(working),
                  "platforms_skipped": skipped,
                  "request_count": limiter.used})
    return stats
