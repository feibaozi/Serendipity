"""Read-only projection of a single run. Opening the page never enqueues work."""
from contextlib import nullcontext
from app.research_lab import dialogue, result_team_review


def read(root, project, approval, *, snapshot=None):
    dialogue.read_dialogue(root, project)  # Check local ownership before revealing run existence.
    with (nullcontext(snapshot) if snapshot is not None else dialogue.connection(root)) as db:
        if not db.in_transaction:
            db.execute("BEGIN")
        start = db.execute("""SELECT json_type(s.document,'$.result_review_release') AS release_type
                            FROM flow_v2_plans p JOIN flow_v2_starts s
                            ON p.plan_hash=json_extract(s.document,'$.plan_hash')
                            WHERE p.project_id=? AND s.approval_id=?""",(project,approval)).fetchone()
        if start is None:
            raise FileNotFoundError("run unavailable")
        view = result_team_review.status(db, root, project, approval)
        if view["state"] in ("conflict","not_applicable"):
            return view
        row = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='result_review_handoffs'").fetchone():
            row = db.execute("SELECT * FROM result_review_handoffs WHERE approval_id=?", (approval,)).fetchone()
        if row is None and view["state"] == "not_reviewed":
            return view
        if row is None or any(row[k] != view[k] for k in ("project_id","attempt_id","plan_hash")):
            return dict(view,state="conflict",reason="交接与运行身份不一致。",roles=[],summary=None)
        if view["state"] == "not_reviewed":
            unavailable = ("原复核许可已过期或不再匹配，未派工。" if start["release_type"] == "object"
                           else "未配置角色运输，未派工。")
            state,reason = {"unavailable":("unavailable",unavailable),
                            "pending":("pending","成功回执已登记，尚无专员回执。"),
                            "claimed":("pending","已领取但尚无回执；不会因刷新重发。"),
                            "failed":("partial","复核交接失败，原运行状态不变。")}.get(
                                row["state"],("conflict","交接与复核账本状态不一致。"))
            return dict(view,state=state,reason=reason,roles=[],summary=None)
        if row["state"] == "failed":
            return dict(view,state="partial",reason="复核中断；保留已有意见，不标记通过。",summary=None)
        if row["state"] == "claimed":
            return dict(view,state="pending",reason="复核交接尚未完成，不发布通过结论。",summary=None)
        if row["state"] != "returned" or view["state"] not in ("reviewed","partial") or view["summary"] is None:
            return dict(view,state="conflict",reason="交接终态与负责人回执不一致。",summary=None)
        return view
