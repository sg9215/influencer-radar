import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RADAR = os.path.join(ROOT, "scripts", "radar.py")


def _run(args, cwd):
    return subprocess.run([sys.executable, RADAR] + args, cwd=cwd,
                          capture_output=True, text=True, timeout=300)


@pytest.fixture
def workdir(tmp_path):
    # copy config into a scratch dir so we never touch the repo db
    import shutil
    shutil.copy(os.path.join(ROOT, "config.yaml"),
                str(tmp_path / "config.yaml"))
    return str(tmp_path)


def test_cli_help(workdir):
    r = _run(["--help"], workdir)
    assert r.returncode == 0
    for cmd in ("doctor", "collect", "vet", "excel", "diff", "templates",
                "report", "delete-person", "retention", "demo", "selfcheck"):
        assert cmd in r.stdout


def test_cli_demo(workdir):
    r = _run(["demo", "--out", "demo-output"], workdir)
    assert r.returncode == 0, r.stderr
    assert "Demo run complete" in r.stdout
    assert "synthetic and fictional" in r.stdout
    xlsx = os.path.join(workdir, "demo-output", "demo-influencer-radar.xlsx")
    assert os.path.isfile(xlsx)


def test_cli_templates_render_and_write(workdir):
    r = _run(["templates", "--lang", "hi", "--handle", "@demo_creator",
              "--out", "draft.txt"], workdir)
    assert r.returncode == 0, r.stderr
    text = open(os.path.join(workdir, "draft.txt"), encoding="utf-8").read()
    assert "DRAFT ONLY" in text
    assert "paid partnership" in text.lower()
    assert "demo_creator" in text


def test_cli_templates_list(workdir):
    r = _run(["templates", "--list"], workdir)
    assert r.returncode == 0
    assert "hi" in r.stdout and "or" in r.stdout


def test_cli_doctor_reports_missing_binary(workdir):
    # agent-reach is not installed in CI; the doctor must degrade
    # gracefully with guidance instead of crashing
    r = _run(["doctor"], workdir)
    assert r.returncode == 1
    assert "not installed" in r.stdout or "agent-reach" in r.stdout


def test_cli_delete_person(workdir):
    r = _run(["demo", "--out", "d"], workdir)
    assert r.returncode == 0
    r = _run(["--db", os.path.join("d", "demo.db"), "delete-person",
              "@demo_star_one"], workdir)
    assert r.returncode == 0
    assert "Deleted all personal data" in r.stdout
    r = _run(["--db", os.path.join("d", "demo.db"), "report", "--handle",
              "demo_star_one"], workdir)
    assert r.returncode == 1  # person no longer exists


def test_cli_output_path_traversal_refused(workdir):
    r = _run(["demo", "--out", "d"], workdir)
    assert r.returncode == 0
    r = _run(["--db", os.path.join("d", "demo.db"), "digest", "--out",
              "../escape.md"], workdir)
    assert r.returncode != 0
    assert "refusing" in r.stdout or "refusing" in r.stderr
    assert not os.path.exists(os.path.join(workdir, "..", "escape.md"))


def test_cli_selfcheck(workdir):
    r = _run(["selfcheck"], workdir)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SELF-CHECK PASSED" in r.stdout


def test_cli_no_command_shows_help(workdir):
    r = _run([], workdir)
    assert r.returncode == 0
    assert "usage" in r.stdout.lower()
