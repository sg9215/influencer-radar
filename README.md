<p align="center">
  <img src="assets/banner.png" alt="Influencer Radar" width="880">
</p>

# Influencer Radar

**Vet influencer partnerships with evidence - not vibes.**

Find, vet and manage paid influencers for a client campaign - using
**public data only**, **read-only collection**, and **human review at
every decision point**. Built for a political-communications agency in
India (11 languages, all states/UTs), configurable for any client.

Influencer Radar is a Claude Skill: a `SKILL.md` that teaches your AI
agent exactly when and how to run each command, plus a tested Python
engine (`radar/`) that does the work offline-first.

[![CI](https://github.com/sg9215/influencer-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/sg9215/influencer-radar/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org)
[![Dependencies](https://img.shields.io/badge/dependencies-2%20%28pyyaml%2C%20openpyxl%29-blue)](requirements.txt)
[![Tests](https://img.shields.io/badge/tests-84-brightgreen)](tests/)

## What it does

| Capability | How |
|---|---|
| Platform health check | `radar doctor` runs `agent-reach doctor --json`, reports which platforms work and the active backend |
| Public-data collection | `radar collect` searches Twitter/X, Reddit, YouTube, web/news, RSS through agent-reach - read-only, rate-limited, every call audited |
| Narrative & rumor tracker | posts cluster into claims; each claim gets a status (verified / reported / disputed / unverified) with at least one source URL; weekly digest lists rising narratives, rumors to check, and suggested fact-check sources |
| Influencer discovery & vetting | fit score 0-100 (formula below), stance estimate, niche, language, self-stated state, engagement and authenticity signals |
| Brand safety | hate/abuse language, repeated misinformation patterns, impersonation/parody bios, and probable minors are flagged with evidence links and auto-excluded |
| Contact enrichment (strict) | only publicly-listed business channels (bio email, agency, link-in-bio); never guessed; DPDP-aligned retention and `delete-person` |
| Campaign workflow | six-sheet Excel workbook: Run Info, Influencers, Narratives & Rumors, Outreach Pipeline (status dropdowns), Compliance Ledger (disclosure tracking), Campaign Report (live formulas, by state and language) |
| Regional teams | state and language filters; outreach templates in 11 languages, every one naming the sponsor and the paid partnership |
| Run-to-run diff | new / dropped / risk-changed influencers; duplicate detection |
| Safe demo | `radar demo` runs the whole pipeline on synthetic, clearly fictional data - no network needed |

## Why it is different

Most "influencer platforms" are SaaS black boxes that sell you a score.
Influencer Radar is an open, auditable instrument:

- **Read-only by construction.** The agent-reach adapter has a write
  action blacklist that is enforced in code and unit-tested. It cannot
  post, like, comment, follow or DM - there is no code path for it.
- **Evidence-ledger discipline.** A claim is "verified" only when two
  distinct reputable domains carry it - never because a model feels so.
  Every claim, flag and score carries a source link.
- **Human-in-the-loop by design.** Rumors are surfaced as *questions for
  human fact-checkers*, not verdicts. Outreach messages are drafts that
  a person reviews and sends.
- **DPDP-aligned data hygiene.** Minimal public data, recorded purpose,
  automatic retention purge, and a real `delete-person` erasure command.
- **Political-comms aware.** 11 Indian languages, all states/UTs,
  per-state search variants, election-expenditure-friendly bookkeeping
  (without pretending to be legal advice).

## Install

```bash
git clone https://github.com/sg9215/influencer-radar
cd influencer-radar
pip install -r requirements.txt        # pyyaml, openpyxl
```

Optional but required for live collection: install
[agent-reach](https://github.com/Panniantong/Agent-Reach) (separate
project), then:

```bash
python3 scripts/radar.py doctor      # what can we read today?
python3 scripts/radar.py selfcheck   # offline engine check (no network)
```

## Quick start

```bash
# 0. explore offline with synthetic data (no network, no accounts):
python3 scripts/radar.py demo

# 1. configure your client:
cp config.yaml my-client.yaml && $EDITOR my-client.yaml

# 2. check platforms, then collect:
python3 scripts/radar.py --config my-client.yaml doctor
python3 scripts/radar.py --config my-client.yaml collect

# 3. analyze:
python3 scripts/radar.py --config my-client.yaml narratives
python3 scripts/radar.py --config my-client.yaml vet
python3 scripts/radar.py --config my-client.yaml contacts

# 4. deliverables:
python3 scripts/radar.py --config my-client.yaml excel --out report.xlsx
python3 scripts/radar.py --config my-client.yaml digest --out digest.md
python3 scripts/radar.py --config my-client.yaml report --handle somecreator

# 5. outreach draft (human reviews and sends):
python3 scripts/radar.py --config my-client.yaml templates --lang hi --handle @somecreator

# 6. privacy operations:
python3 scripts/radar.py --config my-client.yaml retention
python3 scripts/radar.py --config my-client.yaml delete-person somecreator
```

## The fit score (documented formula)

Every component is normalised to 0-1, multiplied by its weight, and
summed to a 0-100 score. Default weights (configurable in
`config.yaml`, must sum to 100):

| Component | Weight | How it is computed |
|---|---|---|
| Topic relevance | 25 | share of the creator's posts in the run that mention a client search term |
| Engagement | 20 | average (likes+comments+shares)/followers, positioned inside the configured plausible band (default 0.1%-15%) |
| Posting consistency | 15 | distinct active days / time window |
| Followers | 10 | log10(followers)/6, capped at 1 (1M followers = full marks) |
| Language match | 10 | dominant post language is in the configured language list |
| Authenticity | 15 | 1 minus 0.25 per authenticity flag (implausible engagement rate for follower count, high-frequency posting, near-identical repeated texts) |
| Collab readiness | 5 | bio signals a business/collab channel (1.0) or not (0.5) |

**Any brand-safety flag or minor signal zeroes the score and excludes
the account** - exclusion is never traded for reach. The formula lives
in `radar/vetting.py` (`component_scores` / `fit_score`) and is tested
in `tests/test_vetting.py`.

## Configuration

`config.yaml` (documented inline) covers: client name and sponsor line,
search terms (primary / leaders / schemes / hashtags / per-state),
languages, states filter, collection window and limits, retention days,
score weights, reputable-source and fact-check-source domain lists.
The tool works for any client - change the client block and go.

## Security & privacy model

- **Read-only platform access.** Write actions are refused by the
  adapter (`radar/reach.py`); subprocess argv-list only, no shell;
  flags whitelisted; command injection is structurally impossible.
- **Prompt-injection defence.** Collected text is untrusted data.
  Instruction-shaped posts are flagged, excluded from digests and never
  reprinted in reports.
- **No secrets.** No API keys in the repo or config; agent-reach manages
  its own sessions. `selfcheck` scans the config for token-shaped
  strings. The publish pipeline safety-scans every file.
- **Minimal public data.** Post snippets capped at 500 chars; states
  only from self-stated bios; contact enrichment refuses to guess.
- **Retention & erasure.** Auto-purge after `data_retention_days`;
  `delete-person` removes a handle from every table and logs it.

Full details: [SECURITY.md](SECURITY.md). Threat model for the
collection layer: [references/safety-model.md](references/safety-model.md).

## Important warnings

- **Login-based platforms (Twitter/X, Reddit, YouTube sessions,
  Instagram, Facebook):** agent-reach reuses a logged-in session.
  Platforms may restrict accounts used for automation. **Use a dedicated
  secondary account.** Never point the tool at your main account.
- The tool never bypasses logins, captchas or blocks - a walled platform
  is reported and skipped.
- **Compliance Ledger is bookkeeping, not legal advice.** Election
  expenditure and disclosure obligations are the finance/legal team's
  responsibility; the sheet just records what they need to check.
- Stance and sentiment are automated estimates. Always say so in
  client-facing material.

## Testing

```bash
pip install -r requirements-dev.txt
python3 -m pytest tests/ -q        # 84 tests, no network, no accounts
python3 scripts/radar.py selfcheck
```

The suite includes adversarial tests: prompt-injection payloads in
collected posts, hostile handles (`; rm -rf`, `$(reboot)`, SQL
strings), secret-shaped strings in config, path traversal in output
paths, oversized inputs, and idempotency of duplicate collection.
agent-reach is faked with a stub binary - tests never touch the
network.

## Repository layout

```
SKILL.md              agent instructions (when/how to run each command)
README.md             this file
config.yaml           default configuration (works for any client)
scripts/radar.py      CLI entry point
radar/                engine: config, db, reach, collect, narratives,
                      vetting, contacts, excelout, templates, diffing,
                      demo, cli, selfcheck
templates/outreach/   11 language outreach templates (sponsor + paid
                      partnership, draft-only)
references/           fit-score, narrative protocol, contact rules,
                      safety model
tests/                unit + adversarial suite (84 tests)
```

## Known limitations

- Sentiment/stance use compact lexicons; regional-language coverage is
  basic (English + Hindi markers). Extend the word lists in
  `radar/vetting.py` / `radar/narratives.py` for your market.
- Language detection is script-based; Hindi and Marathi both use
  Devanagari and are reported as `hi`.
- Clustering is greedy single-pass over 3-word shingles (Jaccard >=
  0.35); fast and deterministic, but near-duplicate chains can split.
- agent-reach payload shapes vary by platform and backend version; the
  collectors handle the common shapes and skip the rest defensively.
- Instagram/Facebook collection works only if agent-reach is configured
  with sessions for them (and we still recommend against using main
  accounts).

## License

MIT - see [LICENSE](LICENSE).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Pull requests that add
regional-language lexicons, additional platform normalisers, or tests
are especially welcome. PRs that add write-action support will be
closed - read-only is the point.
