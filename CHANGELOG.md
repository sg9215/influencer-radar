# Changelog

All notable changes to this project are documented here. The format
follows Keep a Changelog and the project uses semantic versioning.

## [1.0.1] - 2026-12-12

### Added

- `assets/banner.png`: 1600x420 README banner in the shared portfolio
  design language (dark navy gradient, violet accent, radar motif with
  rings, sweep and contacts).

### Changed

- README: banner at the top, a one-line tagline, and a badge row
  (CI, license, Python, dependencies, tests). No code changes; the
  engine, tests and security model are unchanged from 1.0.0.

## [1.0.0] - 2026-12-03

### Added

- Read-only agent-reach adapter: action whitelist + write blacklist,
  login/captcha/block detection, per-run request budget, inter-command
  delay, full audit log of every invocation.
- Collection normalisers for Twitter/X, Reddit, YouTube, web and RSS
  payload shapes (defensive; unusual payloads skipped safely).
- Narrative & rumor tracker: shingle clustering into claims, statuses
  (verified / reported / disputed / unverified) from reputable and
  fact-check domain lists, velocity and sentiment estimates (labelled),
  weekly digest with suggested fact-check sources.
- Influencer vetting: documented 0-100 fit score with configurable
  weights, stance and niche estimates, engagement and authenticity
  signals, self-stated state extraction, brand-safety flags with
  evidence links, automatic exclusion of minors and flagged accounts.
- Strict contact enrichment: verbatim public business emails, agency
  and link-in-bio handling with manual steps, DM fallback, DPDP-aligned
  purpose recording, retention purge, `delete-person` erasure.
- Excel workbook: Run Info, Influencers, Narratives & Rumors, Outreach
  Pipeline (status dropdowns), Compliance Ledger (payment + disclosure
  tracking), Campaign Report with live formulas by state and language;
  frozen headers, filters, conditional formatting for risk and overdue
  follow-ups.
- Outreach templates in 11 languages (English, Hindi, Bengali, Tamil,
  Telugu, Malayalam, Marathi, Gujarati, Punjabi, Kannada, Odia), each
  naming the client as sponsor and stating the paid partnership;
  draft-only, never auto-sent.
- Run-to-run diff (new / dropped / risk-changed) and duplicate
  detection; one-page vetting reports with evidence links.
- Demo mode: full synthetic pipeline on a fictional client, no network.
- `selfcheck`: offline engine invariants + demo integration check.
- 84 tests including adversarial suite (prompt injection, command
  injection, path traversal, secret leakage, oversized inputs,
  idempotency), all offline via a stubbed agent-reach binary.
