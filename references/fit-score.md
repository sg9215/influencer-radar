# Fit Score - documented formula

The overall fit score is a 0-100 integer. Any brand-safety flag or
minor signal sets it to 0 and excludes the account outright.

## Components

Each component is normalised to [0, 1]:

| # | Component | Default weight | Normalisation |
|---|---|---|---|
| 1 | Topic relevance | 25 | (# of the creator's posts in the run that mention any client search term) / (their total posts in the run) |
| 2 | Engagement | 20 | (avg engagement rate - band_low) / (band_high - band_low), clamped to [0,1]; band defaults to [0.001, 0.15] |
| 3 | Posting consistency | 15 | distinct active days / collection time window, capped at 1 |
| 4 | Followers | 10 | log10(max(followers,1)) / 6, capped at 1 (1,000,000 followers = 1.0) |
| 5 | Language match | 10 | dominant detected language is in the configured list = 1.0, else 0.5 |
| 6 | Authenticity | 15 | 1.0 - 0.25 x (number of authenticity flags), floored at 0 |
| 7 | Collab readiness | 5 | bio matches collab/business markers = 1.0, else 0.5 |

Engagement rate = (likes + comments + shares) / followers, averaged over
the creator's posts in the run.

## Score

```
fit_score = round( sum(weight_c x component_c) / 100 x 100 )
```

With all components at 1.0 the score is 100. Weights are configurable
in `config.yaml` (`scoring.weights`) and must sum to 100 - the config
loader enforces this.

## Authenticity flags (each costs 0.25)

1. Followers >= 100k and engagement rate above the configured band
   (implausibly high - possible engagement pods).
2. Followers >= 10k and engagement rate below the band (possible
   bought followers).
3. More than 20 posts/day average over the run (high-frequency
   posting).
4. Fewer than 40% unique texts among >= 5 posts (near-identical
   repetition - bot-like).

## Exclusions (score forced to 0)

- Hate/abuse language in posts (evidence: the post URL).
- Repeated misinformation-pattern posts (>= 3 posts matching rumor
  shape markers - evidence URLs attached).
- Impersonation/parody signals in the bio.
- Any minor signal in the bio (school/class references, stated age
  under 18, "teen").

Excluded accounts appear in the workbook with `Excluded = Y` so the
decision is visible and auditable, not silently dropped.

## Interpretation guidance

- 0-39: not a fit for paid work on this campaign.
- 40-69: possible niche fit; check the one-page report and evidence.
- 70-100: strong candidate; still require human sign-off.

The score is an automated estimate to RANK a shortlist for human
review. It is not a measure of quality, ethics or effectiveness, and it
must never be the sole basis for a hiring or payment decision.
