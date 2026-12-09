"""图表事件标注 —— 从 DB 读取异动+催化，自动标注在时间序列图上"""
import pandas as pd
from datetime import date, timedelta


def get_event_annotations(days_back: int = 30) -> list:
    """获取最近N天的异动事件和催化事件，返回可用于 Plotly 图表标注的列表"""
    events = []
    try:
        from db.connection import get_conn
        conn = get_conn()
        start = (date.today() - timedelta(days=days_back)).isoformat()
        rows = conn.execute(
            "SELECT date, event_type, severity, theme_name, description FROM anomaly_events WHERE date>=? AND is_reviewed=0 ORDER BY date DESC LIMIT 20",
            (start,)
        ).fetchall()
        conn.close()
        for r in rows:
            events.append({
                "date": r[0],
                "label": f"{r[1][:12]}",
                "text": r[4] or r[3] or r[1],
                "severity": r[2],
                "marker_color": {"P0": "red", "P1": "orange", "P2": "gold", "P3": "gray"}.get(r[2], "gray"),
            })
    except Exception:
        pass
    return events


def add_event_markers_to_fig(fig, events: list, y_min: float = 0, y_max: float = 100):
    """在 Plotly 图表上添加事件标注竖线"""
    for ev in events[:10]:
        try:
            fig.add_vline(
                x=ev["date"], line_width=1, line_dash="dot",
                line_color=ev["marker_color"], opacity=0.5,
                annotation_text=ev["label"], annotation_position="top",
            )
        except Exception:
            pass
    return fig
