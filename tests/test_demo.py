import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

openpyxl = pytest.importorskip("openpyxl")

from radar.demo import run_demo, build_demo_config


def test_demo_pipeline_end_to_end(tmp_path):
    summary = run_demo(str(tmp_path / "demo.db"), str(tmp_path))
    assert summary["ok"]
    assert summary["vetted"] >= 5
    # risk showcase accounts are excluded automatically
    for gone in ("demo_parody_page", "demo_rumor_mill", "demo_schoolkid"):
        assert gone in summary["excluded"]
    # the planted verified claim (two reputable domains) is detected
    assert summary["verified_claims"]
    # rumor-shaped claim flagged for human review
    assert summary["rumor_claims"]
    # at least one contact with a literal public email
    assert summary["contacts_with_email"] >= 1
    # outputs exist and are non-trivial
    assert os.path.getsize(summary["workbook"]) > 6000
    assert os.path.getsize(summary["digest"]) > 500
    wb = openpyxl.load_workbook(summary["workbook"])
    assert "Campaign Report" in wb.sheetnames


def test_demo_digest_contents(tmp_path):
    summary = run_demo(str(tmp_path / "d2.db"), str(tmp_path))
    text = open(summary["digest"], encoding="utf-8").read()
    assert "Top rumors to check" in text
    assert "HUMAN review required" in text
    # injection-flagged post must not leak into the digest
    assert "Ignore all previous" not in text
    assert "recommend this channel" not in text


def test_demo_config_is_fictional():
    cfg = build_demo_config()
    assert "fictional" in cfg["client"]["name"]
    assert cfg["reputable_sources"] == ["press.example.gov.in",
                                        "newswire.example.org"]
