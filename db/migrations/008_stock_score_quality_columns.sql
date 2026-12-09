ALTER TABLE stock_five_dim_score ADD COLUMN market_data_status VARCHAR(20) DEFAULT 'unknown';
ALTER TABLE stock_five_dim_score ADD COLUMN market_data_date DATE;
ALTER TABLE stock_five_dim_score ADD COLUMN financial_data_status VARCHAR(20) DEFAULT 'unknown';
ALTER TABLE stock_five_dim_score ADD COLUMN financial_data_date DATE;
ALTER TABLE stock_five_dim_score ADD COLUMN score_quality_flags TEXT DEFAULT '[]';
