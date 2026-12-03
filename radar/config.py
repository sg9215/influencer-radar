"""Configuration loading and validation for Influencer Radar."""
import os
import sys

try:
    import yaml
    _HAVE_YAML = True
except ImportError:  # pragma: no cover - exercised via direct module tests
    yaml = None
    _HAVE_YAML = False

from . import mini_yaml

# All 28 states + 8 UTs (post-2019 reorganisation)
STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand",
    "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan",
    "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
    "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli "
    "and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
    "Lakshadweep", "Puducherry",
]

LANGUAGES = ["en", "hi", "bn", "ta", "te", "ml", "mr", "gu", "pa", "kn", "or"]

PLATFORMS = ["twitter", "reddit", "youtube", "web", "rss", "instagram", "facebook"]

DEFAULTS = {
    "client": {"name": "Unnamed Client", "sponsor_line": "Unnamed Client"},
    "search_terms": {"primary": [], "leaders": [], "schemes": [],
                     "hashtags": [], "per_state": {}},
    "languages": list(LANGUAGES),
    "states": [],
    "collection": {
        "time_window_days": 14, "min_followers": 5000,
        "max_requests_per_run": 120, "delay_seconds": 2,
        "platforms": ["twitter", "reddit", "youtube", "web", "rss"],
    },
    "privacy": {"data_retention_days": 90},
    "scoring": {
        "weights": {"relevance": 25, "engagement": 20, "consistency": 15,
                    "followers": 10, "language": 10, "authenticity": 15,
                    "collab": 5},
        "engagement_rate_band": [0.001, 0.15],
    },
    "reputable_sources": [],
    "fact_check_sources": [],
}


class ConfigError(ValueError):
    pass


def _merge(base, override):
    out = dict(base)
    for key, value in (override or {}).items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _validate(cfg):
    for section in ("client", "search_terms", "collection", "privacy", "scoring"):
        if section not in cfg or not isinstance(cfg[section], dict):
            raise ConfigError("missing config section: %s" % section)
    if not cfg["client"].get("name"):
        raise ConfigError("client.name is required")
    st = cfg["search_terms"]
    terms = []
    for key in ("primary", "leaders", "schemes", "hashtags"):
        val = st.get(key) or []
        if not isinstance(val, list):
            raise ConfigError("search_terms.%s must be a list" % key)
        terms.extend(val)
    per_state = st.get("per_state") or {}
    if not isinstance(per_state, dict):
        raise ConfigError("search_terms.per_state must be a mapping")
    for state in per_state:
        if state not in STATES:
            raise ConfigError(
                "per_state key %r is not a recognised Indian state/UT" % state)
    if not terms and not per_state:
        raise ConfigError("at least one search term is required")
    langs = cfg.get("languages") or LANGUAGES
    bad = [l for l in langs if l not in LANGUAGES]
    if bad:
        raise ConfigError("unsupported language codes: %s" % ", ".join(bad))
    states = cfg.get("states") or []
    bad = [s for s in states if s not in STATES]
    if bad:
        raise ConfigError("unknown states: %s" % ", ".join(bad))
    coll = cfg["collection"]
    for num_key in ("time_window_days", "min_followers",
                    "max_requests_per_run", "delay_seconds"):
        if not isinstance(coll.get(num_key), int) or coll[num_key] < 0:
            raise ConfigError("collection.%s must be a non-negative integer" % num_key)
    plats = coll.get("platforms") or []
    bad = [p for p in plats if p not in PLATFORMS]
    if bad:
        raise ConfigError("unknown platforms: %s (known: %s)"
                          % (", ".join(bad), ", ".join(PLATFORMS)))
    if cfg["privacy"].get("data_retention_days", 90) < 1:
        raise ConfigError("privacy.data_retention_days must be >= 1")
    weights = cfg["scoring"]["weights"]
    total = sum(weights.values())
    if total != 100:
        raise ConfigError("scoring weights must sum to 100, got %d" % total)
    band = cfg["scoring"]["engagement_rate_band"]
    if len(band) != 2 or band[0] >= band[1]:
        raise ConfigError("engagement_rate_band must be [low, high] with low < high")
    return cfg


def load(path):
    """Load and validate a config file. Raises ConfigError with a
    copy-pasteable fix message on any problem."""
    if not os.path.isfile(path):
        raise ConfigError("config file not found: %s" % path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        if _HAVE_YAML:
            data = yaml.safe_load(text)
        else:
            data = mini_yaml.loads(text)
    except Exception as exc:  # yaml errors vary; normalise them
        if not _HAVE_YAML:
            raise ConfigError(
                "could not parse config (PyYAML not installed and the "
                "built-in parser did not understand this file). "
                "Fix: pip install pyyaml")
        raise ConfigError("could not parse %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise ConfigError("config root must be a mapping")
    return _validate(_merge(DEFAULTS, data))


def all_search_terms(cfg):
    """Flat list of search terms: primary + leaders + schemes + hashtags
    + per-state variants, de-duplicated in stable order."""
    st = cfg["search_terms"]
    terms = []
    for key in ("primary", "leaders", "schemes", "hashtags"):
        terms.extend(st.get(key) or [])
    for state in sorted(st.get("per_state") or {}):
        terms.extend(st["per_state"][state] or [])
    seen, out = set(), []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def state_filter(cfg):
    """Set of states to keep; empty set = keep all."""
    return set(cfg.get("states") or [])


def domain_lists(cfg):
    return (set(cfg.get("reputable_sources") or []),
            set(cfg.get("fact_check_sources") or []))


def warn_yaml():
    if not _HAVE_YAML:
        sys.stderr.write(
            "NOTE: PyYAML is not installed; using the built-in subset "
            "parser. For full YAML support run: pip install pyyaml\n")
    return _HAVE_YAML
