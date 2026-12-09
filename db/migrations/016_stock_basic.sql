CREATE TABLE IF NOT EXISTS stock_basic (
    stock_code VARCHAR(20) PRIMARY KEY,
    stock_name VARCHAR(80) NOT NULL,
    ts_code VARCHAR(20),
    exchange VARCHAR(20),
    list_status VARCHAR(10) DEFAULT 'L',
    source VARCHAR(50),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stock_basic_name ON stock_basic(stock_name);
CREATE INDEX IF NOT EXISTS idx_stock_basic_ts_code ON stock_basic(ts_code);
