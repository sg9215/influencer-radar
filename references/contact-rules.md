# Contact Enrichment Rules (strict)

The rule set below is enforced in `radar/contacts.py` and tested in
`tests/test_vetting.py` and `tests/test_security.py`. If a request
falls outside these rules, the answer is no.

## Allowed sources (public business channels only)

In priority order:

1. **Email or business contact literally present in the public bio or
   About text.** Extracted verbatim by regex from the creator's own
   public text. Confidence: high if business/collab wording is present,
   medium otherwise.
2. **A listed management agency** (bio says "managed by", "agency",
   "talent management", "represented by"). We record that an agency is
   listed and mark the agency lookup as a manual step. Confidence:
   medium.
3. **A link-in-bio page or their own website.** We record the URL;
   a human opens it and uses whatever contact channel the creator
   publicly lists there. Confidence: low; manual step.
4. **Captcha-gated business emails** (e.g. YouTube's "reveal email"
   flow). Recorded as a manual step; never automated.
5. **Nothing public** -> the record reads "Not found, use platform DM".

## Prohibited - always

- Guessing or pattern-generating emails (firstname@domain, info@,
  press@, ...). The test suite asserts recorded emails are substrings
  of the public bio text.
- Data brokers, leaked databases, scraped archives, reverse email or
  phone lookups.
- Personal phone numbers or home addresses (never stored, never
  searched for).
- Contacting anyone through channels not publicly listed for business.
- Storing private-appearing data found incidentally.

## Data recorded per contact

- value, source URL, date found, confidence (high/medium/low),
- purpose ("paid-collaboration inquiry for client campaign ..."),
- manual step, when a human is required.

## India DPDP Act principles (operationalised)

| Principle | Implementation |
|---|---|
| Purpose limitation | every contact row records its purpose string |
| Data minimisation | only the business channel, verbatim, from public text |
| Storage limitation | `radar retention` purges rows older than `data_retention_days` (default 90) |
| Erasure | `radar delete-person <handle>` deletes every row about a handle across all tables and writes a deletion record |
| Accuracy | confidence levels and source URLs kept with every value; nothing inferred |

This is a good-faith operational alignment, not a legal compliance
certification.
