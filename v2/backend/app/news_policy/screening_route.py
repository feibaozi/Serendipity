"""Select a default for new scopes; preserve the executor of an existing scope."""
import json

from app.news_policy.model_transport import settings
from app.news_policy.traversal import CONTRACT, DEEPSEEK_CONTRACT

CONTRACTS = {'jev': CONTRACT, 'deepseek': DEEPSEEK_CONTRACT}


def screening_default(conn):
    if conn.execute("SELECT 1 FROM sqlite_schema WHERE name='news_screening_route_v2'").fetchone():
        row = conn.execute('SELECT route FROM news_screening_route_v2 WHERE singleton=1').fetchone()
        if row:
            return row[0]
    return settings().get('NEWS_SCREENING_PROVIDER', 'jev')


def write_screening_default(conn, route):
    if route not in CONTRACTS:
        raise ValueError('unknown_news_screening_provider')
    conn.execute("CREATE TABLE IF NOT EXISTS news_screening_route_v2 ("
                 "singleton INTEGER PRIMARY KEY CHECK (singleton=1), "
                 "route TEXT NOT NULL CHECK (route IN ('jev','deepseek')))")
    conn.execute('INSERT INTO news_screening_route_v2 VALUES (1,?) '
                 'ON CONFLICT(singleton) DO UPDATE SET route=excluded.route', (route,))


def scoped_provider(conn, news_id, runtime, default):
    rows = conn.execute('''SELECT r.input_json FROM news_screening_run_v2 r
        WHERE r.news_id=? AND NOT EXISTS (
          SELECT 1 FROM news_screening_supersession_v2 s WHERE s.run_key=r.run_key)
        ORDER BY r.status='pending',r.created_at,r.run_key''', (news_id,))
    for row in rows:
        saved = json.loads(row[0])
        network = saved['network']
        if (saved['recall']['index_hash'] == runtime['index'].index_hash
                and network['graph'] == runtime['graph'] and network['profiles'] == runtime['profiles']):
            contract = network.get('screening_contract', CONTRACT)
            for route, value in CONTRACTS.items():
                if value == contract:
                    return route
    return default
