# Security Policy

## Supported versions

Only the latest release line (see CHANGELOG) receives security fixes.

## Reporting a vulnerability

Open a GitHub security advisory or contact the maintainer via the
repository's issue tracker with the label `security`. Please do not
open public issues with exploitable details.

## Security posture

- **Read-only platform access, enforced in code.** The agent-reach
  adapter refuses all write-shaped actions; there is no override.
  See `radar/reach.py` and `references/safety-model.md`.
- **No secrets in the repository.** No API keys, tokens or cookies are
  stored or logged. `selfcheck` scans configuration for token-shaped
  strings. The release pipeline safety-scans every file before
  publication.
- **Untrusted data treated as untrusted.** Collected post text is
  never executed, never followed as instructions, and
  injection-shaped content is flagged and withheld from reports.
- **Least privilege.** The engine needs no network access of its own;
  all platform reads flow through agent-reach under the user's own
  credentials and rate limits. Tests run fully offline.
- **Local data minimisation.** Public data only; retention purge and
  per-handle erasure built in (DPDP-aligned).

## Verification

```bash
python3 -m pytest tests/ -q    # includes the adversarial suite
python3 scripts/radar.py selfcheck
```
