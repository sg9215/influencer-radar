import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar import config as cfgmod
from radar import mini_yaml


def test_load_default_config():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = cfgmod.load(os.path.join(root, "config.yaml"))
    assert cfg["client"]["name"] == "Bharatiya Janata Party (BJP)"
    assert cfg["collection"]["time_window_days"] == 14
    assert cfg["collection"]["min_followers"] == 5000
    assert cfg["collection"]["delay_seconds"] == 2
    assert cfg["privacy"]["data_retention_days"] == 90
    assert "hi" in cfg["languages"] and len(cfg["languages"]) == 11


def test_all_search_terms_dedup():
    cfg = {"search_terms": {"primary": ["A", "A"], "leaders": ["B"],
                            "schemes": [], "hashtags": ["#C"],
                            "per_state": {"Bihar": ["D"], "Goa": ["B"]}}}
    assert cfgmod.all_search_terms(cfg) == ["A", "B", "#C", "D"]


def test_validation_errors():
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.load("/nonexistent/file.yaml")
    base = {"client": {"name": "X"},
            "search_terms": {"primary": ["x"]},
            "collection": {"time_window_days": 14, "min_followers": 1,
                           "max_requests_per_run": 5, "delay_seconds": 1,
                           "platforms": ["twitter"]},
            "privacy": {"data_retention_days": 90},
            "scoring": {"weights": {"relevance": 50, "engagement": 50},
                        "engagement_rate_band": [0.001, 0.15]}}
    bad = dict(base, collection=dict(base["collection"], platforms=["myspace"]))
    with pytest.raises(cfgmod.ConfigError):
        cfgmod._validate(bad)
    bad = dict(base, scoring={"weights": {"relevance": 40, "engagement": 50},
                              "engagement_rate_band": [0.001, 0.15]})
    with pytest.raises(cfgmod.ConfigError):
        cfgmod._validate(bad)
    bad = dict(base, search_terms={"primary": ["x"], "per_state": {"Narnia": ["y"]}})
    with pytest.raises(cfgmod.ConfigError):
        cfgmod._validate(bad)
    bad = dict(base, languages=["xx"])
    with pytest.raises(cfgmod.ConfigError):
        cfgmod._validate(bad)


def test_defaults_fill_missing_sections(tmp_path):
    p = tmp_path / "min.yaml"
    p.write_text(
        "client:\n  name: Test Co\nsearch_terms:\n  primary: [Test]\n")
    cfg = cfgmod.load(str(p))
    assert cfg["collection"]["delay_seconds"] == 2
    assert cfg["scoring"]["weights"]["relevance"] == 25


def test_mini_yaml_subset():
    text = """
# comment
client:
  name: "Quoted, Co"   # trailing comment
search_terms:
  primary: [A, "B C"]
  per_state: {}
numbers:
  small: 5
  ok: true
list:
  - one
  - "two three"
"""
    data = mini_yaml.loads(text)
    assert data["client"]["name"] == "Quoted, Co"
    assert data["search_terms"]["primary"] == ["A", "B C"]
    assert data["numbers"] == {"small": 5, "ok": True}
    assert data["list"] == ["one", "two three"]


def test_mini_yaml_rejects_unknown():
    with pytest.raises(mini_yaml.MiniYamlError):
        mini_yaml.loads("a: &anchor x\n")
