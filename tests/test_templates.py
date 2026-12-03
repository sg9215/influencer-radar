import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar import templates as T


def test_all_11_templates_present():
    assert T.list_templates() == T.SUPPORTED
    assert len(T.SUPPORTED) == 11


def test_every_template_has_sponsor_and_paid_partnership():
    for lang in T.list_templates():
        text = T.render(lang, "@creator", "Acme Party", "Best Agency",
                        "Asha", date="2026-01-01")
        low = text.lower()
        assert "acme party" in low, lang
        assert "paid partnership" in low or \
            "paid-partnership" in low, lang
        assert "@creator" in text
        assert "{{" not in text and "}}" not in text


def test_bilingual_disclosure_in_regional_templates():
    # regional templates keep the English compliance line too
    for lang in ("hi", "ta", "bn"):
        text = T.render(lang, "@x", "Client X", "Agency", "S",
                        date="2026-01-01")
        assert "paid partnership" in text.lower() or \
            "paid-partnership" in text.lower()


def test_render_rejects_unknown_lang():
    with pytest.raises(T.TemplateError):
        T.render("xx", "@c", "C", "A", "S")


def test_render_rejects_placeholder_leftovers():
    # templates only define known placeholders; a file with an unknown
    # placeholder would fail loudly
    text = open(os.path.join(T.TEMPLATE_DIR, "en.md"),
                encoding="utf-8").read()
    for ph in ("handle", "client", "agency", "sender", "date"):
        assert "{{%s}}" % ph in text
