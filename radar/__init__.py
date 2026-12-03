"""Influencer Radar - find, vet and manage paid influencers for a client
campaign, using public data only, read-only collection, and human review.

This package is deliberately dependency-light (stdlib + PyYAML + openpyxl)
and never performs write actions on any social platform.
"""

__version__ = "1.0.0"

DISCLAIMER = (
    "Influencer Radar collects PUBLIC data via read-only operations only. "
    "Stance, sentiment and fit scores are automated estimates, not facts. "
    "Claims are surfaced for HUMAN verification; nothing here is a legal "
    "or compliance judgement."
)
