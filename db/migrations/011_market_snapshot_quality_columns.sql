-- Market snapshot source and quality metadata.

ALTER TABLE market_snapshot ADD COLUMN total_volume_unit VARCHAR(40);
ALTER TABLE market_snapshot ADD COLUMN source VARCHAR(50);
ALTER TABLE market_snapshot ADD COLUMN quality_status VARCHAR(20);
ALTER TABLE market_snapshot ADD COLUMN quality_flags TEXT;
ALTER TABLE market_snapshot ADD COLUMN updated_at TIMESTAMP;
