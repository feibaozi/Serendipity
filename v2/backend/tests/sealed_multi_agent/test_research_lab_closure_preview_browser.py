import json
import re
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

import test_research_lab_description_evidence_browser as parent
from test_research_lab_description_evidence_browser import API, key, lab, open_review
from test_research_lab_evidence_conversation_browser import bundle, conversation
from test_research_lab_round_reading import frozen


@pytest.fixture(autouse=True)
def package_work(monkeypatch):
    monkeypatch.setattr(parent, "WORK", parent.WORK.with_name("p4a-closure-preview-qa"))


@pytest.fixture
def qa(lab):
    page, a, b, calls = lab
    _, previews = frozen()
    cards, urls, reads, traffic, downloads = {}, {}, [], [], []
    packet = parent.AUDITS / "2026-11-18-research-lab-description-live/freeze.json"
    original = json.loads(packet.read_text(encoding="utf8"))["packets"]["D01"]["original_text"]
    for title, detail in [(original, a), ("关联研究（隔离问题原文）", b)]:
        project, approval = key(detail)
        url = f"{API}projects/{project}/runs/{approval}/followup/decision-card"
        attempt = detail["provenance"]["attempt_id"]
        preview = previews[project, approval]
        version = preview["context_hash"] or "original:" + preview["handoff_hash"]
        # Project the archived round receipt into the decision-card read contract.
        fields = ("input_hash", "actions", "decision", "round_stop_preview", "research_problem_solved",
                  "unresolved_questions", "budget", "authorized_to_execute", "external_allowed", "automatic_next_round")
        cards[url] = dict({k: preview[k] for k in fields}, project_id=project, approval_id=approval, attempt_id=attempt,
                          suggestion_hash=preview["decision_hash"], handoff_decision_hash="c"*64,
                          scope_record_hash=None, question_version=dict(
                              state="confirmed" if preview["context_hash"] else "original",
                              version_key=version, original_question=title, question=title,
                              supports_followup=bool(preview["context_hash"])))
        urls[attempt] = url

    def replay(route):
        request = route.request
        if request.method != "GET" or request.url not in cards:
            return route.fallback()
        calls.append(("GET", request.url))
        reads.append(request.url)
        card = cards[request.url]
        if card is None:
            return route.fulfill(status=503, body="offline")
        return route.fulfill(json=card)

    page.route("**/*", replay)
    page.context.on("request", lambda r: traffic.append((r.method, r.url, r.headers, r.post_data)))
    page.on("download", lambda d: downloads.append(d.suggested_filename))
    page.set_default_timeout(5000)
    data = SimpleNamespace(page=page, a=a, b=b, cards=cards, reads=reads, calls=calls, traffic=traffic,
                           url_a=urls[a["provenance"]["attempt_id"]], url_b=urls[b["provenance"]["attempt_id"]])
    yield data
    assert not downloads
    assert all(method == "GET" for method, *_ in traffic)


def delay_one_response(page, url):
    page.evaluate("""url=>{
      const fetchNow=window.fetch.bind(window);
      window.fetch=async (...args)=>{
        const response=await fetchNow(...args);
        if(response.url!==url) return response;
        window.fetch=fetchNow;
        const text=await response.text();
        await new Promise(resolve=>window.deliverOld=resolve);
        return new Response(text,{headers:{'Content-Type':'application/json'}});
      };
    }""", url)


def manifest(page):
    return page.get_by_role("tabpanel", name="本轮审阅", exact=True).get_by_test_id("research-closure-preview")


def toggle(panel):
    panel.locator("summary").first.click()


def refresh(panel):
    panel.get_by_role("button", name=re.compile("刷新")).click()


def no_submission(panel):
    expect(panel.get_by_role("button", name=re.compile("确认|批准|归档|导出|生成|提交"))).to_have_count(0)
    expect(panel.locator("a[download]")).to_have_count(0)


def test_frozen_manifest_draft_and_read_budget(qa):
    page, detail = qa.page, qa.a
    open_review(page, detail)
    start = list(qa.calls)
    assert qa.reads == []
    draft = conversation(page).get_by_label("用户原话")
    marker = "QA-P4a-draft-4fd278"
    draft.fill(marker)
    panel = manifest(page)
    toggle(panel)
    card = qa.cards[qa.url_a]
    for value in (card["question_version"]["question"], card["question_version"]["version_key"],
                  card["suggestion_hash"], *detail["result"]["limitations"]):
        expect(panel).to_contain_text(value)
    p = detail["provenance"]
    for field in ("project_id", "approval_id", "attempt_id", "plan_hash", "source_hash", "snapshot_sha256"):
        expect(panel).to_contain_text(p[field])
    for field in ("project_id", "approval_id", "attempt_id"):
        expect(panel).not_to_contain_text(qa.b["provenance"][field])
    assets = panel.locator("ul").first.get_by_role("listitem")
    expect(assets).to_have_count(4)
    for name in ("report.html", "bundle.json", "result.json", "observations.parquet"):
        expect(assets.filter(has_text=name)).to_contain_text(p["artifacts"][name])
    for phrase in ("只列当前一次运行", "不是最终报告", "不是结项凭据", "本页未保存的续谈不会进入清单",
                   "本轮可停：是", "未宣称问题已解决", "未登记未决事项"):
        expect(panel).to_contain_text(phrase)
    for value in ("669", *detail["dataset"]["symbols"], detail["dataset"]["start"], detail["dataset"]["end"]):
        expect(panel).to_contain_text(value)
    no_submission(panel)
    expect(panel).not_to_contain_text(marker)
    assert qa.calls == start + [("GET", qa.url_a)]
    toggle(panel)
    expect(draft).to_have_value(marker)
    toggle(panel)
    panel.locator("summary").first.dblclick()
    if not panel.evaluate("el=>el.open"):
        toggle(panel)
    expect(panel).to_contain_text(p["attempt_id"])
    assert qa.calls == start + [("GET", qa.url_a)]
    refresh(panel)
    expect(panel).to_contain_text(card["question_version"]["question"])
    expect(draft).to_have_value(marker)
    expect(panel).not_to_contain_text(marker)
    page.get_by_role("button", name="关闭本次结果").click()
    expect(page.get_by_role("region", name="本次运行结果")).to_have_count(0)
    page.wait_for_load_state("networkidle")
    assert qa.calls == start + [("GET", qa.url_a)] * 2
    assert marker not in repr(qa.traffic)


def test_late_card_cannot_replace_selected_run(qa):
    page = qa.page
    open_review(page, qa.a)
    delay_one_response(page, qa.url_a)
    toggle(manifest(page))
    page.wait_for_function("!!window.deliverOld")
    open_review(page, qa.b)
    panel = manifest(page)
    toggle(panel)
    expect(panel).to_contain_text("不是可核对的量比描述结果")
    page.evaluate("async()=>{window.deliverOld();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
    expect(panel).to_contain_text(qa.b["provenance"]["attempt_id"])
    expect(panel).to_contain_text("未形成完整清单")
    expect(panel).not_to_contain_text(qa.cards[qa.url_a]["question_version"]["question"])
    expect(panel).not_to_contain_text(qa.a["provenance"]["attempt_id"])
    assert qa.reads == [qa.url_a]


def test_refresh_replaces_question_and_discloses_unresolved(qa):
    open_review(qa.page, qa.a)
    panel = manifest(qa.page)
    toggle(panel)
    card = qa.cards[qa.url_a]
    old = card["question_version"]["version_key"]
    expect(panel).to_contain_text(old)
    expect(panel).to_contain_text("未登记未决事项")
    q = card["question_version"]
    q.update(state="confirmed", question="新版本待核对的问题", version_key="e"*64)
    assert "context_hash" not in card
    # Optional cross-check in this test projection only; the shipping card omits context_hash.
    card.update(context_hash=q["version_key"], suggestion_hash="f"*64, round_stop_preview=False,
                unresolved_questions=[dict(action_key="open", remaining_question="尚缺对照样本")])
    refresh(panel)
    for text in (q["version_key"], q["question"], card["suggestion_hash"], "本轮可停：否", "未决：尚缺对照样本"):
        expect(panel).to_contain_text(text)
    for text in (old, "未登记未决事项", "本轮可停：是"):
        expect(panel).not_to_contain_text(text)
    q.update(version_key="a"*64, question="错配问题不得进入清单")
    refresh(panel)
    expect(panel).to_contain_text("问题版本指纹不一致")
    for text in (q["question"], q["version_key"], card["context_hash"], "尚缺对照样本"):
        expect(panel).not_to_contain_text(text)
    no_submission(panel)
    card["context_hash"] = q["version_key"]
    q["state"] = "stale"
    refresh(panel)
    expect(panel).to_contain_text("问题版本已失效")
    expect(panel).not_to_contain_text("尚缺对照样本")
    expect(panel).not_to_contain_text(q["version_key"])
    no_submission(panel)
    assert qa.reads == [qa.url_a]*4


@pytest.mark.parametrize("fault,reason", [
    ("offline", "决策卡不可用"), ("no_suggestion", "建议或未决状态缺失"),
    ("attempt", "执行回执不一致"), ("snapshot", "result.json 来源或快照不一致"),
    ("asset", "report.html 缺少产物指纹"),
])
def test_incomplete_manifest_never_claims_empty_or_resolved(qa, fault, reason):
    card = qa.cards[qa.url_a]
    if fault == "offline":
        qa.cards[qa.url_a] = None
    elif fault == "no_suggestion":
        del card["unresolved_questions"]
    elif fault == "attempt":
        card["attempt_id"] = qa.b["provenance"]["attempt_id"]
    elif fault == "snapshot":
        qa.a["result"]["source_ref"]["snapshot_sha256"] = "0"*64
    else:
        del qa.a["provenance"]["artifacts"]["report.html"]
    open_review(qa.page, qa.a)
    panel = manifest(qa.page)
    toggle(panel)
    for text in (reason, "状态未知", "未形成完整清单"):
        expect(panel).to_contain_text(text)
    for text in ("未登记未决事项", "本轮可停：是", "回执标记问题已解决", card["question_version"]["version_key"]):
        expect(panel).not_to_contain_text(text)
    no_submission(panel)


def test_missing_statistic_not_zero_or_other_stock(qa):
    stats = qa.a["result"]["statistics"]
    del stats[0]["median"]
    open_review(qa.page, qa.a)
    panel = manifest(qa.page)
    toggle(panel)
    for idx, stat in enumerate(stats):
        row = panel.get_by_role("row").filter(has=qa.page.get_by_role("rowheader", name=stat["stock_code"]))
        cells = row.get_by_role("cell")
        expect(cells.nth(2)).to_have_text(str(stat["n"]))
        expect(cells.nth(4)).to_have_text("未记录" if idx == 0 else str(stat["median"]))
    expect(panel).to_contain_text(qa.cards[qa.url_a]["suggestion_hash"])
