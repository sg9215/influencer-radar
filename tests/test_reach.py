import json
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar import reach as R


# ---------------------------------------------------------------- whitelist
def test_write_actions_refused():
    for bad in (["twitter", "post", "hello"], ["twitter", "tweet", "x"],
                ["reddit", "comment", "abc"], ["twitter", "dm", "@user"],
                ["youtube", "like", "id"], ["twitter", "follow", "x"],
                ["reddit", "vote", "id"]):
        with pytest.raises(R.WriteRefused):
            R.validate_command(bad)


def test_blacklist_wins_over_whitelist():
    # "comment" would be read-ish but is on the blacklist -> refused
    with pytest.raises(R.WriteRefused):
        R.validate_command(["reddit", "comment", "post-id"])


def test_read_actions_allowed():
    for ok in (["twitter", "search", "BJP"], ["reddit", "read", "url"],
               ["youtube", "search", "modi", "--limit", "10"],
               ["doctor", "--json"], ["channels"], ["web", "read", "url"]):
        channel, action, args = R.validate_command(ok)
        assert channel and action


def test_unknown_actions_and_flags_rejected():
    with pytest.raises(R.ReachError):
        R.validate_command(["twitter", "hack", "x"])
    with pytest.raises(R.ReachError):
        R.validate_command(["twitter", "search", "q", "--exec", "rm"])
    with pytest.raises(R.ReachError):
        R.validate_command(["twitter"])
    with pytest.raises(R.ReachError):
        R.validate_command([])


def test_command_injection_is_inert():
    # shell metacharacters stay inside ONE argv element; no shell is used
    channel, action, args = R.validate_command(
        ["twitter", "search", "q; rm -rf /"])
    assert args == ["q; rm -rf /"]
    channel, action, args = R.validate_command(
        ["twitter", "search", "$(reboot)"])
    assert args == ["$(reboot)"]


def test_control_characters_rejected():
    with pytest.raises(R.ReachError):
        R.validate_command(["twitter", "search", "q\x00x"])


# ---------------------------------------------------------------- limiter
def test_rate_limiter_budget_and_delay():
    lim = R.RateLimiter(max_requests=2, delay_seconds=0.01)
    lim.click()
    lim.click()
    with pytest.raises(R.BudgetExceeded):
        lim.click()
    lim2 = R.RateLimiter(max_requests=0, delay_seconds=0)
    for _ in range(50):
        lim2.click()  # 0 = unlimited for the test


# ---------------------------------------------------------------- fake CLI
FAKE = r'''#!/usr/bin/env python3
import json, sys
argv = sys.argv[1:]
if argv[:2] == ["doctor", "--json"]:
    print(json.dumps({"backend": "chrome-cookies", "channels": {
        "twitter": {"ok": True}, "reddit": {"ok": True},
        "youtube": {"ok": False}}}))
    sys.exit(0)
if argv[:2] == ["twitter", "search"]:
    q = argv[2] if len(argv) > 2 else ""
    print(json.dumps({"results": [
        {"url": "https://x/%d-1" % (abs(hash(q)) % 9999),
         "text": "Post about %s" % q,
         "author": {"screen_name": "testuser", "followers": 12000,
                    "bio": "digital creator | collabs: biz@test.example"},
         "likes": 100, "comments": 10, "created_at": "2026-01-02"}]}))
    sys.exit(0)
if argv[:2] == ["reddit", "search"]:
    print(json.dumps({"children": [
        {"data": {"permalink": "https://reddit/r/p/%d" % (abs(hash(q)) % 9999),
                  "selftext": "Discussion %s" % q, "author": "redditor_1",
                  "score": 55, "num_comments": 5}}]}))
    sys.exit(0)
if argv[:2] == ["twitter", "post"]:
    print("posted"); sys.exit(0)
if "captcha" in " ".join(argv).lower():
    sys.stderr.write("captcha required, please login\n"); sys.exit(2)
sys.stderr.write("unknown command\n"); sys.exit(1)
'''


@pytest.fixture
def fake_reach(tmp_path):
    d = tmp_path / "bin"
    d.mkdir()
    exe = d / "agent-reach"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    audit = []
    r = R.Reach(binary=str(exe),
                limiter=R.RateLimiter(50, 0),
                audit_fn=lambda a, c, n: audit.append((a, c, n)))
    return r, audit


def test_doctor_parses_platforms(fake_reach):
    r, _ = fake_reach
    info = r.doctor()
    assert info["installed"] and info["ok"]
    assert info["backend"] == "chrome-cookies"
    assert info["platforms"]["twitter"] is True
    assert info["platforms"]["youtube"] is False


def test_search_roundtrip_and_audit(fake_reach):
    r, audit = fake_reach
    res = r.search("twitter", "BJP")
    assert res.ok and res.data["results"]
    assert any(a[0][1:3] == ["twitter", "search"] for a in audit)


def test_not_installed(tmp_path):
    r = R.Reach(binary=str(tmp_path / "nope"),
                limiter=R.RateLimiter(5, 0), audit_fn=lambda *a: None)
    res = r.search("twitter", "x")
    assert res.reason == "not_installed"
    assert not res.ok


def test_login_wall_detected(tmp_path):
    d = tmp_path / "bin2"
    d.mkdir()
    exe = d / "agent-reach"
    exe.write_text('#!/usr/bin/env python3\n'
                   'import sys; sys.stderr.write("captcha required, please '
                   'login\\n"); sys.exit(2)\n')
    exe.chmod(0o755)
    r = R.Reach(binary=str(exe), limiter=R.RateLimiter(5, 0),
                audit_fn=lambda *a: None)
    res = r.search("twitter", "q")
    assert not res.ok
    assert res.reason in ("login_wall", "blocked")
