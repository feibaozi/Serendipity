CREATE TABLE IF NOT EXISTS financial_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code VARCHAR(20) NOT NULL,
    stock_name VARCHAR(50),
    report_period VARCHAR(20) NOT NULL,
    publish_date DATE NOT NULL,
    revenue REAL DEFAULT 0,
    revenue_yoy REAL DEFAULT 0,
    net_profit REAL DEFAULT 0,
    net_profit_yoy REAL DEFAULT 0,
    gross_margin REAL DEFAULT 0,
    net_margin REAL DEFAULT 0,
    roe REAL DEFAULT 0,
    debt_ratio REAL DEFAULT 0,
    operating_cf REAL DEFAULT 0,
    goodwill_ratio REAL DEFAULT 0,
    pledge_ratio REAL DEFAULT 0,
    total_assets REAL DEFAULT 0,
    total_equity REAL DEFAULT 0,
    eps REAL DEFAULT 0,
    bps REAL DEFAULT 0,
    source VARCHAR(30),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(stock_code, report_period)
);
CREATE INDEX IF NOT EXISTS idx_financial_stock ON financial_data(stock_code);
CREATE INDEX IF NOT EXISTS idx_financial_publish ON financial_data(publish_date);

CREATE TABLE IF NOT EXISTS news_flash (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    news_id VARCHAR(100) UNIQUE NOT NULL,
    title TEXT NOT NULL,
    content TEXT,
    ctime VARCHAR(30),
    date DATE NOT NULL,
    source VARCHAR(50),
    url TEXT,
    importance VARCHAR(20) DEFAULT 'normal',
    keywords_matched TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_news_flash_date ON news_flash(date);
CREATE INDEX IF NOT EXISTS idx_news_flash_importance ON news_flash(importance);

CREATE TABLE IF NOT EXISTS block_trade (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE NOT NULL,
    stock_code VARCHAR(20),
    stock_name VARCHAR(50),
    price REAL DEFAULT 0,
    volume REAL DEFAULT 0,
    premium_pct REAL DEFAULT 0,
    buyer_seat TEXT,
    seller_seat TEXT,
    source VARCHAR(30),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, stock_code, price, volume, buyer_seat, seller_seat)
);
CREATE INDEX IF NOT EXISTS idx_block_trade_date ON block_trade(date);
CREATE INDEX IF NOT EXISTS idx_block_trade_stock ON block_trade(stock_code);

