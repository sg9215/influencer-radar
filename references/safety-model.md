# Safety Model

## What Influencer Radar will never do

Enforced in code (`radar/reach.py`), not just documentation:

- **No write actions on any platform.** The adapter validates every
  command against a read-only whitelist and a write blacklist
  (`post`, `tweet`, `reply`, `retweet`, `share`, `comment`, `like`,
  `follow`, `unfollow`, `dm`, `message`, `send`, `publish`, `upload`,
  `delete`, `edit`, `vote`, `submit`, `subscribe`, `react`,
  `report` ...). The blacklist wins over the whitelist. There is no
  `--force-write`, no override flag, no hidden path.
- **No bypassing of logins, captchas or blocks.** Marker strings in
  agent-reach output (login required, captcha, blocked, 429, forbidden)
  cause the query to be skipped and reported. Never retried past the
  budget, never circumvented.
- **No auto-sending of messages.** Outreach templates are rendered to
  files/stdout with a DRAFT ONLY banner. There is no send capability to
  disable.

## Threat model and mitigations

| Threat | Mitigation |
|---|---|
| Prompt injection via collected posts | instruction-shape patterns flagged at collection; excluded from claims/digests; never reprinted in reports; SKILL.md tells the agent that post text is untrusted data |
| Command injection via handles/queries | subprocess with argv lists, no shell; flags whitelisted; handles normalised (first whitespace token, capped); tests plant `; rm -rf`, `$(reboot)`, backticks, SQL strings |
| Path traversal via output paths | `..` refused; absolute paths outside cwd require `--allow-outside`; tested |
| Credential leakage | no secrets in code or config; selfcheck scans config for token shapes; publish pipeline scans every file; tests scan generated outputs |
| Oversized/hostile payloads | snippets capped at 500 chars, bios 600, URLs 600; counts coerced to non-negative ints |
| Runaway collection | per-run request budget + delay enforced by RateLimiter; `BudgetExceeded` ends collection gracefully; per-command timeout |
| Duplicate/side-effect writes | upserts are idempotent by URL/handle; double collection verified harmless |
| SQL injection | every query parameterised; hostile-handle tests |
| Harm to critics / private individuals | no doxxing capability (addresses/phones never collected); abuse and harassment language in a creator's own posts flags and excludes *them* from campaigns |

## Brand safety

Creators are auto-excluded (score 0, `Excluded = Y` in the workbook)
for: hate/abuse language, repeated misinformation-pattern posting,
impersonation/parody bios, and any minor signal. Every flag carries an
evidence URL so a human can audit the exclusion.

## Human-in-the-loop points

- Rumor claims are QUESTIONS for fact-checkers, never verdicts.
- Stance/sentiment/fit are labelled automated estimates.
- Outreach drafts are reviewed and sent by a person.
- The Compliance Ledger records what finance/legal must verify; it is
  not legal or election-law advice.

## Responsible use

Influencer Radar is for finding and vetting public voices for
disclosed, paid partnerships. It must not be used to harass, silence or
surveil critics, to build undisclosed astroturf campaigns, or to
process data about private individuals. If a use case needs deception
to work, this tool will not help with it.
