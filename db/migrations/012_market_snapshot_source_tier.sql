-- Market snapshot source grading.

ALTER TABLE market_snapshot ADD COLUMN source_tier VARCHAR(40);
