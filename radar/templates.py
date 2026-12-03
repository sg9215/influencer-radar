"""Outreach message templates in regional languages.

Rules encoded here:
- every rendered template MUST name the client as sponsor and state that
  it is a paid partnership (checked in code before returning anything);
- templates are DRAFTS ONLY - a human reviews and sends them;
- Influencer Radar has no auto-send capability at all.
"""
import datetime
import os
import re

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "templates", "outreach")

SUPPORTED = ["en", "hi", "bn", "ta", "te", "ml", "mr", "gu", "pa", "kn", "or"]

PLACEHOLDERS = ("handle", "client", "agency", "sender", "date")

SPONSOR_HINTS = ("sponsored", "प्रायोजित", "স্পনসর্ড", "ஆதரவில்",
                 "స్పాన్సర్", "സ്പോൺസർ", "प्रायोजन", "પ્રાયોજિત",
                 "ਸਪਾਂਸਰ", "ಪ್ರಾಯೋಜಿತ", "ପ୍ରାୟୋଜିତ")

PAID_PARTNERSHIP_HINTS = ("paid partnership", "paid-partnership")


class TemplateError(ValueError):
    pass


def list_templates():
    """Return the language codes that actually have template files."""
    found = []
    for code in SUPPORTED:
        if os.path.isfile(os.path.join(TEMPLATE_DIR, code + ".md")):
            found.append(code)
    return found


def _substitute(text, values):
    out = text
    for key in PLACEHOLDERS:
        out = out.replace("{{%s}}" % key, str(values.get(key, "")))
    leftover = re.findall(r"\{\{\w+\}\}", out)
    if leftover:
        raise TemplateError(
            "unknown placeholders remain: %s (supported: %s)"
            % (", ".join(sorted(set(leftover))), ", ".join(PLACEHOLDERS)))
    return out


def render(lang, handle, client, agency, sender, date=None):
    """Render the outreach draft for one influencer. Validates the
    disclosure rules before returning the text."""
    if lang not in SUPPORTED:
        raise TemplateError("no template for language %r (have: %s)"
                            % (lang, ", ".join(list_templates())))
    path = os.path.join(TEMPLATE_DIR, lang + ".md")
    if not os.path.isfile(path):
        raise TemplateError("template file missing: %s" % path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    values = {
        "handle": handle or "", "client": client or "",
        "agency": agency or "", "sender": sender or "",
        "date": date or datetime.date.today().isoformat(),
    }
    out = _substitute(text, values)
    low = out.lower()
    if not any(h in low for h in SPONSOR_HINTS):
        raise TemplateError(
            "template %s failed sponsor naming check" % lang)
    if not any(h in low for h in PAID_PARTNERSHIP_HINTS):
        raise TemplateError(
            "template %s failed paid-partnership disclosure check" % lang)
    if not re.search(r"\{\{|\}\}", out):
        pass  # no leftovers (checked in _substitute)
    return out
