"""Read-only adapter for the agent-reach CLI (https://github.com/Panniantong/Agent-Reach).

SECURITY RULES ENFORCED HERE (non-negotiable):
- Only read-style actions are ever executed (action whitelist + write
  blacklist). Posting, liking, commenting, following and DMing are refused.
- Only known flags are passed through; every argument is a single argv
  element (subprocess without shell), so command injection is impossible.
- Login walls, captchas and blocks are detected and SKIPPED with a warning.
  The adapter never attempts to bypass them.
- Every invocation is written to the audit log.
- A per-run request budget and a delay between calls are enforced.
"""
import json
import re
import shlex
import subprocess
import time

# Read-style actions we allow, per agent-reach's documented command surface
# (agent-reach <channel> <action> [args]).
READ_ACTIONS = {
    "search", "read", "user", "profile", "tweets", "thread", "comments",
    "info", "subtitles", "transcript", "feed", "hot", "trending", "latest",
    "details", "videos", "posts",
}

# Anything write-shaped is refused outright, even if it somehow also appears
# in READ_ACTIONS (defence in depth: the blacklist wins).
WRITE_ACTIONS = {
    "post", "tweet", "reply", "retweet", "share", "comment", "comments_post",
    "like", "unlike", "follow", "unfollow", "dm", "message", "send",
    "publish", "upload", "delete", "edit", "vote", "submit", "subscribe",
    "react", "report",
}

ALLOWED_FLAGS = {"--json", "--limit", "--lang", "--help", "--max", "--id"}

# Standalone/diagnostic commands (no channel).
META_COMMANDS = {"doctor", "channels", "status", "help", "version"}

BLOCK_MARKERS = (
    "login required", "log in", "please login", "not logged in",
    "captcha", "challenge", "blocked", "rate limit", "429",
    "unauthorized", "403", "forbidden", "session expired",
)


class ReachError(Exception):
    pass


class BudgetExceeded(ReachError):
    pass


class WriteRefused(ReachError):
    """Raised when a write action is requested - this is a hard failure."""


class ReachResult(object):
    def __init__(self, ok, exit_code, stdout, stderr, data, reason=""):
        self.ok = ok
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.data = data
        self.reason = reason  # "", "not_installed", "login_wall", "blocked", "error"

    def __repr__(self):
        return "ReachResult(ok=%s, reason=%s)" % (self.ok, self.reason)


def validate_command(parts):
    """Validate an agent-reach argv. Returns (channel, action, args).
    Raises WriteRefused / ReachError. Pure function - unit tested directly."""
    if not parts:
        raise ReachError("empty command")
    parts = [str(p) for p in parts]
    head = parts[0].lower()
    if head in META_COMMANDS:
        flags = [p for p in parts[1:]]
        bad = [f for f in flags if f.startswith("-") and f not in ALLOWED_FLAGS]
        if bad:
            raise ReachError("flag not allowed: %s" % bad[0])
        return head, head, flags
    channel = head
    if len(parts) < 2:
        raise ReachError("missing action for channel %r" % channel)
    action = parts[1].lower()
    if action in WRITE_ACTIONS:
        raise WriteRefused(
            "WRITE ACTION REFUSED: %r on %r - Influencer Radar is "
            "read-only; it never posts, likes, comments, follows or DMs"
            % (action, channel))
    if action not in READ_ACTIONS:
        raise ReachError(
            "action %r is not on the read-only whitelist for %r" % (action, channel))
    args = [str(p) for p in parts[2:]]
    for a in args:
        if a.startswith("-") and a not in ALLOWED_FLAGS:
            raise ReachError("flag not allowed: %s" % a)
    # an argv element may contain ';' or '|' - that is SAFE because no shell
    # is involved; we still reject obvious control chars for log hygiene
    for a in [channel, action] + args:
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", a):
            raise ReachError("control characters in arguments")
    return channel, action, args


class RateLimiter(object):
    def __init__(self, max_requests, delay_seconds):
        self.max_requests = max(0, int(max_requests))
        self.delay = max(0.0, float(delay_seconds))
        self.used = 0
        self._last = 0.0

    def click(self):
        if self.max_requests and self.used >= self.max_requests:
            raise BudgetExceeded(
                "request budget of %d exhausted for this run" % self.max_requests)
        gap = time.time() - self._last
        if self.used and self.delay and gap < self.delay:
            time.sleep(self.delay - gap)
        self.used += 1
        self._last = time.time()


class Reach(object):
    """Execute read-only agent-reach commands with auditing and limits."""

    def __init__(self, audit_fn=None, limiter=None, binary="agent-reach",
                 timeout=90, sleep=time.sleep):
        self.binary = binary
        self.timeout = timeout
        self.audit_fn = audit_fn or (lambda argv, code, note: None)
        self.limiter = limiter or RateLimiter(120, 2)
        self._sleep = sleep  # injectable for tests
        self.doctor_cache = None

    # -- low level -----------------------------------------------------
    def _run(self, argv):
        channel, action, args = validate_command(argv)
        self.limiter.click()
        cmd = [self.binary] + [channel, action] + args if channel != action \
            else [self.binary] + [action] + args
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout,
                shell=False)
            code = proc.returncode
            out, err = proc.stdout or "", proc.stderr or ""
        except FileNotFoundError:
            self.audit_fn(cmd, None, "agent-reach not installed")
            return ReachResult(False, None, "", "",
                               None, reason="not_installed")
        except subprocess.TimeoutExpired:
            self.audit_fn(cmd, None, "timeout after %ss" % self.timeout)
            return ReachResult(False, None, "", "", None, reason="timeout")
        note = "ok" if code == 0 else "exit %d" % code
        self.audit_fn(cmd, code, note)
        blob = (out + "\n" + err).lower()
        if code != 0:
            for marker in BLOCK_MARKERS:
                if marker in blob:
                    return ReachResult(False, code, out, err, None,
                                       reason="login_wall" if "login" in marker
                                       or "session" in marker else "blocked")
        data = None
        stripped = out.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                data = json.loads(stripped)
            except ValueError:
                data = None
        return ReachResult(code == 0, code, out, err, data,
                           reason="" if code == 0 else "error")

    # -- higher level --------------------------------------------------
    def doctor(self):
        """Run `agent-reach doctor --json`. Returns a dict:
        {installed, ok, platforms: {...}, backend: str, raw}."""
        if self.doctor_cache is not None:
            return self.doctor_cache
        res = self._run(["doctor", "--json"])
        info = {"installed": res.reason != "not_installed",
                "ok": res.ok, "backend": "", "platforms": {},
                "raw": (res.stdout or res.stderr or "")[:2000]}
        data = res.data if isinstance(res.data, dict) else None
        if data:
            info["backend"] = str(data.get("backend") or data.get("active") or "")
            # normalise various plausible doctor shapes
            plats = (data.get("channels") or data.get("platforms") or {})
            if isinstance(plats, list):
                plats = {str(p): "unknown" for p in plats}
            if isinstance(plats, dict):
                for key, val in plats.items():
                    if isinstance(val, dict):
                        works = val.get("ok", val.get("working", val.get("status")))
                        info["platforms"][str(key)] = (
                            works is True or works == "ok"
                            or works == "working" or works == "available")
                    else:
                        info["platforms"][str(key)] = bool(val)
        self.doctor_cache = info
        return info

    def search(self, channel, query, limit=None):
        argv = [channel, "search", query]
        if limit:
            argv += ["--limit", str(int(limit))]
        return self._run(argv)

    def read(self, url):
        return self._run(["read", url])

    def profile(self, channel, handle):
        return self._run([channel, "user", handle])


def not_installed_guidance():
    return (
        "agent-reach is not installed (or not on PATH).\n"
        "Install it first (see https://github.com/Panniantong/Agent-Reach),\n"
        "then run:  agent-reach doctor\n"
        "Meanwhile you can explore the tool offline:\n"
        "  python3 scripts/radar.py demo     # synthetic data, no network\n"
        "  python3 scripts/radar.py selfcheck")
