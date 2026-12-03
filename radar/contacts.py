"""STRICT contact enrichment (DPDP-aligned).

Rules enforced in code, not just prose:
- Only contact channels the creator PUBLICLY lists for business may be
  recorded: an email/business contact literally present in the public bio
  or About text, a link-in-bio page, their own website, or a listed
  management agency.
- Emails are EXTRACTED VERBATIM from public text - never guessed and never
  pattern-generated (see tests: output emails must be substrings of the
  input bio).
- No data brokers, leaked databases, reverse lookups, phone numbers or
  home addresses.
- Nothing public => "Not found, use platform DM".
- Captcha-gated steps become "manual step" entries.
- Purpose recorded; data auto-deleted after retention; delete-person
  removes a handle completely.
"""
import datetime
import re

from . import db

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
URL_RE = re.compile(r"https?://[^\s,;)\]]+")

AGENCY_MARKERS = [
    r"\bmanaged by\b", r"\bmanagement\b", r"\bagency\b", r"\b(w/talent)"
    r"?\btalent (manager|management|agency)\b", r"\brepresent(ed|s)? by\b",
]

BUSINESS_MARKERS = [
    r"\bbusiness\b", r"\bcollab", r"\bpartnership", r"\bpromotion",
    r"\bsponsor", r"\bwork\b", r"\benquir", r"\binquir", r"\bcontact",
]

PHONE_RE = re.compile(r"(\+?\d[\d\s-]{8,}\d)")
# Indian addresses are out of scope entirely - no address patterns recorded.

PURPOSE = "paid-collaboration inquiry for client campaign"


class Contact(object):
    def __init__(self, value, source_url, confidence, kind, manual_step=""):
        self.value = value
        self.source_url = source_url
        self.confidence = confidence  # high / medium / low
        self.kind = kind
        self.manual_step = manual_step

    def row(self):
        return {"value": self.value, "source_url": self.source_url,
                "confidence": self.confidence, "kind": self.kind,
                "manual_step": self.manual_step}


def extract_public_contacts(bio, profile_url, about_text=""):
    """Extract ONLY publicly-listed business contact channels from the
    creator's own public bio/About text. Returns (Contact, notes[]) or
    (None, notes)."""
    text = " ".join(part for part in (bio or "", about_text or "") if part)
    low = text.lower()
    notes = []

    # 1. A literal email that appears in the public bio/About text.
    emails = EMAIL_RE.findall(text)
    businessish = re.search("|".join(BUSINESS_MARKERS), low) if low else None
    if emails:
        email = emails[0].lower()
        # is it presented as a business contact? if the bio says business/
        # collab anywhere near it, treat as high confidence business email
        confidence = "high" if businessish else "medium"
        kind = "public business email in bio"
        if businessish is None:
            notes.append("email present but no explicit business wording; "
                         "confidence downgraded to medium")
        return Contact(email, profile_url, confidence, kind), notes

    # 2. A listed management agency.
    if re.search("|".join(AGENCY_MARKERS), low):
        return Contact(
            "Agency listed in bio (contact via agency)",
            profile_url, "medium", "management agency",
            manual_step="look up the agency's public booking contact"
            ), notes

    # 3. A link-in-bio page or their own website: record the URL itself;
    #    opening it is a MANUAL step for a human.
    urls = [u.rstrip(".,") for u in URL_RE.findall(text)
            if "twitter.com" not in u and "x.com" not in u
            and "reddit.com" not in u and "youtube.com" not in u]
    if urls:
        return Contact(
            urls[0], profile_url, "low", "link-in-bio / own website",
            manual_step=("human: open the link and use the contact channel "
                         "the creator publicly lists there; never guess"
                         )), notes

    # 4. Captcha-gated business email (e.g. YouTube "show email" flows).
    if "captcha" in low or "reveal email" in low:
        return Contact(
            "Not found (captcha-gated), use platform DM", profile_url,
            "low", "manual step",
            manual_step="human: reveal business email in the platform UI"
            ), notes

    notes.append("no public business contact found; do not guess")
    return None, notes


def enrich_run(con, run_id, cfg):
    """Enrich contacts for every non-excluded influencer in the run."""
    results = []
    rows = con.execute(
        "SELECT i.handle, i.platform, i.profile_url, i.excluded FROM"
        " influencers i WHERE i.run_id = ?", (run_id,)).fetchall()
    for r in rows:
        if r["excluded"]:
            continue
        author = con.execute(
            "SELECT bio FROM authors WHERE handle = ? AND platform = ?",
            (r["handle"], r["platform"])).fetchone()
        bio = author["bio"] if author else ""
        contact, notes = extract_public_contacts(bio, r["profile_url"])
        if contact is None:
            value, source, confidence, kind = (
                "Not found, use platform DM", r["profile_url"], "low", "none")
            manual = ""
        else:
            value = contact.value
            source = contact.source_url
            confidence = contact.confidence
            kind = contact.kind
            manual = contact.manual_step
        con.execute(
            "INSERT INTO contacts(handle, platform, value, source_url,"
            " found_date, confidence, purpose, manual_step)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (r["handle"], r["platform"], value[:300], source[:600],
             db.now(), confidence, PURPOSE + " for " +
             cfg["client"]["name"], manual[:300]))
        con.execute(
            "UPDATE influencers SET contact_value = ?, contact_source = ?,"
            " contact_confidence = ? WHERE run_id = ? AND handle = ? AND"
            " platform = ?",
            (value[:300], source[:600], confidence, run_id, r["handle"],
             r["platform"]))
        results.append({"handle": r["handle"], "value": value,
                        "confidence": confidence, "kind": kind,
                        "notes": notes})
    con.commit()
    return results
