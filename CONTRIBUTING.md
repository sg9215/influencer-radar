# Contributing

Thank you for considering a contribution.

## Ground rules

1. **Read-only is the point.** PRs that add write actions (posting,
   liking, DMing, following) on any platform will be closed.
2. **Public data only.** No data-broker integrations, no scraped
   private profiles, no guessed contact details.
3. **Human-in-the-loop stays.** Rumors are surfaced for human
   fact-checking; outreach is drafted for human review.
4. **Tests required.** New behaviour needs a test. Security-relevant
   changes need an adversarial test.

## Workflow

1. Fork, create a feature branch.
2. `pip install -r requirements-dev.txt`
3. Make your change; keep the engine dependency-light (stdlib +
   PyYAML + openpyxl).
4. `python3 -m pytest tests/ -q` - all green, no network.
5. `python3 scripts/radar.py selfcheck` - passes.
6. Update README / references / CHANGELOG for user-visible changes.
7. Open a PR describing the problem and the approach.

## Especially welcome

- Regional-language lexicon improvements (sentiment, stance, rumor
  markers) for the 11 supported languages.
- Additional platform payload normalisers (with fixtures from real
  agent-reach output shapes).
- More brand-safety and authenticity signals (with evidence-based
  tests).
- Documentation translations.
