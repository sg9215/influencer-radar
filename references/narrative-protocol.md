# Narrative & Rumor Protocol

Influencer Radar monitors public conversation to support evidence-based
communication. It never invents, amplifies or seeds rumors, and never
writes misleading content.

## Claim lifecycle

1. Posts from a run are clustered by text similarity (3-word shingles,
   Jaccard >= 0.35, greedy single-pass, deterministic order).
2. Clusters with >= 2 posts become **claims** with:
   - a stable ID (`CLM-001`, ...),
   - a summary built from the cluster's most frequent terms,
   - first-seen / last-seen dates from post timestamps,
   - volume, velocity (rising / steady / falling),
   - sentiment (lexicon; labelled "automated estimate"),
   - platforms, languages, and states (from self-stated bios only),
   - **at least one source URL** (the cluster's posts). A claim with no
     URL is dropped, not invented.
3. Statuses follow evidence-ledger discipline:

| Status | Rule |
|---|---|
| `verified` | post URLs include >= 2 DISTINCT domains from `reputable_sources` |
| `reported` | exactly 1 distinct reputable domain |
| `disputed` | any URL domain is in `fact_check_sources` (fact-checkers have covered it) - overrides reputable count |
| `unverified` | anything else |

No model judgement is involved in status assignment - only domain
membership against the configured lists. If the lists are wrong, the
statuses are wrong; curate them in `config.yaml`.

## Rumor handling

Rumor SHAPE markers (`did you know`, `wake up`, `share before it's
deleted`, `the media won't tell you`, `truth about`, excessive caps,
...) are surface heuristics. A match means "worth a human look" - never
"this is false". Claims that are unverified/disputed or rumor-shaped
are listed in the weekly digest under "Top rumors to check (HUMAN
review required)" with their source URLs and suggested fact-checking
sources.

## Weekly digest

`radar digest --out weekly-digest.md` produces:

- top rising narratives (velocity = rising, ranked by volume),
- top rumors to check (unverified/disputed/rumor-shaped) with sources,
- suggested reputable and fact-checking sources,
- hygiene counts (injection-flagged posts excluded, verification rules
  restated).

## Prompt-injection hygiene

Posts matching instruction-shape patterns ("ignore all previous
instructions", "act as", `<|im_start|>`, ...) are flagged at collection
time, excluded from clustering and digests, and their text is never
reprinted in reports. They are counted, and the count is reported -
transparency without amplification.
