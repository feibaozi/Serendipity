"""Shared news-processing reservation policy."""

# 16 primary calls (600s), then four Ark waves at four slots (600s each), plus margin.
GENERATION_LEASE_SECONDS = 3600
