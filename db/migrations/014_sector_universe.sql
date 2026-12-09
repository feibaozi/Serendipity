CREATE TABLE IF NOT EXISTS sector_universe (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sector_code VARCHAR(40) NOT NULL,
    sector_name VARCHAR(100) NOT NULL,
    canonical_name VARCHAR(100),
    sector_type VARCHAR(30) DEFAULT 'concept',
    source VARCHAR(50) DEFAULT '',
    is_active INTEGER DEFAULT 1,
    first_seen_date DATE,
    last_seen_date DATE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(sector_code, sector_type, source)
);
CREATE INDEX IF NOT EXISTS idx_sector_universe_name ON sector_universe(sector_name);
CREATE INDEX IF NOT EXISTS idx_sector_universe_active ON sector_universe(is_active, sector_type);
