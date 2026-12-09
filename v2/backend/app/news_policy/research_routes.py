"""Routes for interactive research only; never used by the daily pipeline."""
import time

from app.news_policy.model_transport import GenerativeTransport, _messages, settings

ROUTES = {'qwen': ('qwen3.7-flash', 'DASHSCOPE_API_KEY'),
          'deepseek': ('deepseek-flash', 'DEEPSEEK_API_KEY')}


def default_route(conn):
    if not conn.execute("SELECT 1 FROM sqlite_schema WHERE name='news_research_route_v2'").fetchone():
        return 'qwen'
    row = conn.execute('SELECT route FROM news_research_route_v2 WHERE singleton=1').fetchone()
    return row[0] if row else 'qwen'


def route_options(conn):
    config = settings()
    return {'default_route': default_route(conn), 'routes': [
        {'id': route, 'model': model, 'configured': bool((config.get(key) or '').strip())}
        for route, (model, key) in ROUTES.items()]}


def write_research_default(conn, route):
    if route not in ROUTES:
        raise ValueError('research_route_invalid')
    conn.execute("CREATE TABLE IF NOT EXISTS news_research_route_v2 ("
                 "singleton INTEGER PRIMARY KEY CHECK (singleton=1), "
                 "route TEXT NOT NULL CHECK (route IN ('qwen','deepseek')))")
    conn.execute('INSERT INTO news_research_route_v2 VALUES (1,?) '
                 'ON CONFLICT(singleton) DO UPDATE SET route=excluded.route', (route,))


def set_default(conn, route):
    with conn:
        write_research_default(conn,route)


def transport_for(route):
    if route == 'deepseek':
        primary = GenerativeTransport.configured().primary
        def official(task):
            start = time.monotonic()
            try:
                reply = primary(task)
            except Exception as exc:
                raise RuntimeError('deepseek_request_failed') from exc
            return {**reply, 'seconds': time.monotonic()-start}
        return official
    if route != 'qwen':
        raise ValueError('research_route_invalid')
    key = settings().get('DASHSCOPE_API_KEY')
    if not key or not key.strip():
        raise ValueError('qwen_api_key_missing')

    def qwen(task):
        from openai import OpenAI, APIError
        start = time.monotonic()
        model = ROUTES['qwen'][0]
        try:
            with OpenAI(api_key=key, base_url='https://dashscope.aliyuncs.com/compatible-mode/v1',
                        max_retries=0, timeout=120) as client:
                result = client.chat.completions.create(model=model, messages=_messages(task),
                    temperature=0, max_tokens=8192, extra_body={'enable_thinking':False},
                    response_format={'type':'json_object'})
        except APIError as exc:
            raise RuntimeError(f'qwen_request_failed:{getattr(exc, "status_code", None) or "connection"}') from exc
        choice = result.choices[0]
        if result.model != model or choice.finish_reason != 'stop' or not choice.message.content:
            raise ValueError('incomplete_qwen_response')
        return {'raw':choice.message.content, 'model':result.model, 'seconds':time.monotonic()-start,
                'usage':result.usage.model_dump() if result.usage else None}
    return qwen
