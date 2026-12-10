import hashlib
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect, sync_playwright

import test_research_lab_description_evidence_browser as parent
from test_research_lab_closure_manifest_browser import digest, projection, show
from test_research_lab_closure_preview_browser import delay_one_response
from test_research_lab_round_reading import frozen


TEMPLATE = "research_project_final_html_v1"
REPORT = b'<!doctype html><h1>Frozen final report</h1><script>document.body.textContent="EXECUTED"</script>'


@pytest.fixture(scope="module")
def bundle():
    build = """
      import {build,normalizePath} from 'vite';import {resolve} from 'node:path';
      const entry=normalizePath(resolve('final-export-qa.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Manifest from './src/pages/ResearchProjectClosurePreview';
        import Result from './src/pages/ResearchRunResult';
        const root=createRoot(document.querySelector('main'));
        window.show=project=>root.render(<Manifest project={project}/>);
        window.run=([project,approval])=>root.render(<Result project={project} approval={approval} onClose={()=>{}}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('final-export-qa.tsx')?entry:null,
          load:id=>id===entry?source:null}],define:{'process.env.NODE_ENV':'"production"'},
        build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """
    return subprocess.run(["node", "--input-type=module", "-e", build], cwd=parent.FRONTEND,
                          stdout=subprocess.PIPE, check=True).stdout


ORIGIN = "https://qa.invalid/"
API = ORIGIN+"api/v2/research-lab/"


def published(binding):
    key = digest({k: v for k, v in binding.items() if k != "manifest_hash"})
    r = dict(binding, export_key=key, report_sha256=hashlib.sha256(REPORT).hexdigest(),
             byte_count=len(REPORT), published_at="2026-11-21T10:30:00+00:00")
    return dict(binding, state="published", receipt=dict(r, export_receipt_hash=digest(r)))


@pytest.fixture
def qa(bundle, monkeypatch):
    a, previews = frozen()
    other = next(k for k in previews if k != parent.key(a))
    b = dict(provenance=dict(project_id=other[0], approval_id=other[1]))
    handlers, calls, bindings, errors, unexpected = {}, [], {}, [], []
    handlers["GET", ORIGIN] = lambda r: r.fulfill(content_type="text/html", body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
    handlers["GET", ORIGIN+"qa.js"] = lambda r: r.fulfill(content_type="application/javascript", body=bundle)
    p, approval = parent.key(a)
    run = f"{API}projects/{p}/runs/{approval}/"
    handlers["GET", run+"result"] = lambda r: r.fulfill(json=a)
    handlers["GET", run+"artifacts/report.html"] = lambda r: r.fulfill(
        content_type="text/html", body="QA report "+a["provenance"]["attempt_id"])
    for detail in (a, b):
        project = parent.key(detail)[0]
        base = API+"projects/"+project+"/"
        manifest = projection(project)
        receipt = dict(project_id=project, epoch=manifest["epoch"], manifest_hash=manifest["manifest_hash"],
                       preview_hash=digest(project+"review"), exclusions=[])
        receipt["receipt_hash"] = digest(receipt)
        bindings[project] = dict(project_id=project, epoch=manifest["epoch"], manifest_hash=manifest["manifest_hash"],
                                 receipt_hash=receipt["receipt_hash"], format="html", template_version=TEMPLATE)
        locked = dict(project_id=project, closed=True, manifest=manifest, receipt=receipt)
        handlers["GET", base+"closure-manifest"] = lambda r, m=manifest: r.fulfill(json=m)
        handlers["GET", base+"closure-status"] = lambda r, s=locked: r.fulfill(json=s)

    def intercept(route):
        req = route.request
        handler = handlers.get((req.method, req.url))
        if handler is None:
            unexpected.append((req.method, req.url))
            return route.abort()
        calls.append((req.method, req.url, req.post_data_json if req.post_data else None))
        handler(route)

    work = parent.WORK.with_name("final-export-browser-qa")
    work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=work) as temp:
        for name in ("TEMP", "TMP", "TMPDIR"):
            monkeypatch.setenv(name, temp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.context.route("**/*", intercept)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(5000)
            page.goto(ORIGIN)
            yield SimpleNamespace(page=page, a=a, b=b, bindings=bindings, handlers=handlers, calls=calls)
            browser.close()
    assert not unexpected and not errors, (unexpected, errors)
    assert all(method == "GET" or (method == "POST" and url.endswith("/final-export"))
               for method, url, _ in calls)


def urls(qa, detail):
    project = parent.key(detail)[0]
    binding = qa.bindings[project]
    post = API+"projects/"+project+"/final-export"
    return binding, post, post+"/"+binding["receipt_hash"]


def open_export(qa, detail):
    panel = show(qa.page, parent.key(detail)[0])
    region = panel.get_by_role("region", name="最终报告导出")
    expect(region).to_have_count(0)
    panel.get_by_role("button", name="查询结项状态").click()
    expect(region).to_be_visible()
    expect(region.get_by_role("button")).to_have_count(0)
    region.get_by_text("课题最终报告", exact=True).click()
    return region


def click(region, name):
    region.get_by_role("button", name=name, exact=True).click()


def double(region, name):
    region.get_by_role("button", name=name, exact=True).evaluate("b=>{b.click();b.click()}")


def export_calls(qa):
    return [c for c in qa.calls if "/final-export" in c[1]]


def body(b, operation):
    return dict(receipt_hash=b["receipt_hash"], format="html", template_version=TEMPLATE,
                operation=operation, confirm_export=True)


def only_query(region):
    expect(region.get_by_role("button")).to_have_text(["查询导出状态"])
    expect(region.locator("iframe")).to_have_count(0)


def original(qa):
    qa.page.evaluate("k=>window.run(k)", parent.key(qa.a))
    frame = qa.page.frame_locator('iframe[title="本次运行原报告"]')
    expect(frame.locator("body")).to_have_text("QA report "+qa.a["provenance"]["attempt_id"])


def test_explicit_generate_and_inert_read_preserve_run_report(qa):
    original(qa)
    b, post, url = urls(qa, qa.a)
    qa.handlers["GET", url] = lambda r: r.fulfill(json=dict(b, state="unpublished", receipt=None))
    qa.handlers["POST", post] = lambda r: r.fulfill(json=published(b))
    qa.handlers["GET", url+"/report"] = lambda r: r.fulfill(body=REPORT, content_type="text/html; charset=utf-8")
    region = open_export(qa, qa.a)
    only_query(region)
    assert not export_calls(qa)
    click(region, "查询导出状态")
    double(region, "生成最终 HTML")
    expect(region).to_contain_text(published(b)["receipt"]["report_sha256"])
    assert export_calls(qa) == [("GET", url, None), ("POST", post, body(b, "generate"))]
    click(region, "阅读最终报告")
    frame = region.locator("iframe")
    expect(frame).to_have_attribute("sandbox", "")
    expect(region.frame_locator("iframe").get_by_role("heading")).to_have_text("Frozen final report")
    click(region, "关闭最终报告")
    expect(frame).to_have_count(0)
    original(qa)
    assert export_calls(qa)[2:] == [("GET", url+"/report", None)]


@pytest.mark.parametrize("lost", [False, True], ids=["non-2xx", "lost-response"])
def test_failed_generation_requires_manual_status(qa, lost):
    b, post, url = urls(qa, qa.a)
    state = dict(b, state="unpublished", receipt=None)
    qa.handlers["GET", url] = lambda r: r.fulfill(json=state)
    qa.handlers["POST", post] = lambda r: r.abort("failed") if lost else r.fulfill(status=409, body="conflict")
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    click(region, "生成最终 HTML")
    expect(region.get_by_role("alert")).to_contain_text("手动查询")
    only_query(region)
    assert export_calls(qa) == [("GET", url, None), ("POST", post, body(b, "generate"))]
    if lost:
        state.update(published(b))
        click(region, "查询导出状态")
        expect(region.get_by_role("button", name="阅读最终报告")).to_be_visible()
        assert export_calls(qa)[2:] == [("GET", url, None)]
    else:
        state.update(state="pending_verification")
        click(region, "查询导出状态")
        expect(region.get_by_role("button")).to_have_text(["查询导出状态", "核实恢复条件"])
        qa.handlers["POST", post] = lambda r: r.fulfill(json=dict(b, state="recovery_ready", receipt=None))
        double(region, "核实恢复条件")
        expect(region).to_contain_text("重新核对写锁和冻结证据")
        assert export_calls(qa)[2:] == [("GET", url, None), ("POST", post, body(b, "check_recovery"))]
        qa.handlers["POST", post] = lambda r: r.fulfill(json=published(b))
        double(region, "恢复最终 HTML 导出")
        expect(region.get_by_role("button", name="阅读最终报告")).to_be_visible()
        assert export_calls(qa)[4:] == [("POST", post, body(b, "recover"))]


@pytest.mark.parametrize("fault", ["project", "epoch", "template", "nested_receipt", "export_key", "report"])
def test_reject_mismatched_status_receipt_or_bytes(qa, fault):
    b, _, url = urls(qa, qa.a)
    data = published(b)
    if fault == "project":
        data["project_id"] = parent.key(qa.b)[0]
    elif fault == "epoch":
        data["epoch"] += 1
    elif fault == "template":
        data["template_version"] += "_wrong"
    elif fault == "nested_receipt":
        data["receipt"]["receipt_hash"] = "0"*64
    elif fault == "export_key":
        data["receipt"]["export_key"] = "f"*64
    qa.handlers["GET", url] = lambda r: r.fulfill(json=data)
    qa.handlers["GET", url+"/report"] = lambda r: r.fulfill(content_type="text/html", body=REPORT.swapcase())
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    if fault == "report":
        click(region, "阅读最终报告")
    expect(region.get_by_role("alert")).to_be_visible()
    only_query(region)
    assert all(method == "GET" for method, _, _ in export_calls(qa))


def test_switch_project_before_generate_receipt_arrives(qa):
    a, post, a_url = urls(qa, qa.a)
    b, _, b_url = urls(qa, qa.b)
    qa.handlers["GET", a_url] = lambda r: r.fulfill(json=dict(a, state="unpublished", receipt=None))
    qa.handlers["POST", post] = lambda r: r.fulfill(json=published(a))
    qa.handlers["GET", b_url] = lambda r: r.fulfill(json=dict(b, state="pending_verification", receipt=None))
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    delay_one_response(qa.page, post)
    click(region, "生成最终 HTML")
    qa.page.wait_for_function("!!window.deliverOld")
    region = open_export(qa, qa.b)
    click(region, "查询导出状态")
    expect(region.get_by_role("button")).to_have_text(["查询导出状态", "核实恢复条件"])
    qa.page.evaluate("async()=>{window.deliverOld(); await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
    expect(region.get_by_role("button")).to_have_text(["查询导出状态", "核实恢复条件"])
    expect(region.get_by_role("button", name="阅读最终报告")).to_have_count(0)
    qa.handlers["GET", b_url] = lambda r: r.fulfill(json=published(b))
    click(region, "查询导出状态")
    expect(region.get_by_role("button", name="阅读最终报告")).to_be_visible()
    assert export_calls(qa) == [("GET", a_url, None), ("POST", post, body(a, "generate"))] + [("GET", b_url, None)]*2


def test_failed_status_and_wrong_post_binding_require_manual_query(qa):
    b, post, url = urls(qa, qa.a)
    qa.handlers["GET", url] = lambda r: r.fulfill(status=503, body="offline")
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    expect(region.get_by_role("alert")).to_contain_text("503")
    only_query(region)
    qa.handlers["GET", url] = lambda r: r.fulfill(json=dict(b, state="unpublished", receipt=None))
    wrong = published(dict(b, manifest_hash="f"*64))
    qa.handlers["POST", post] = lambda r: r.fulfill(json=wrong)
    click(region, "查询导出状态")
    click(region, "生成最终 HTML")
    expect(region.get_by_role("alert")).to_contain_text("不一致")
    only_query(region)
    assert export_calls(qa) == [("GET", url, None)]*2+[("POST", post, body(b, "generate"))]


@pytest.mark.parametrize("code,detail,message", [
    (409, "export_evidence_conflict", "冻结证据损坏或归属不符，不能恢复。"),
    (409, "export_recovery_busy", "未取得导出写锁，无法核实恢复条件。"),
    (409, "unrecognized_internal_reason", "导出操作未成功（409）。"),
    (503, "export_recovery_busy", "导出操作未成功（503）。"),
])
def test_failed_check_then_manual_query_and_already_published(qa, code, detail, message):
    b, post, url = urls(qa, qa.a)
    qa.handlers["GET", url] = lambda r: r.fulfill(json=dict(b, state="pending_verification", receipt=None))
    qa.handlers["POST", post] = lambda r: r.fulfill(status=code, json={"detail": detail})
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    expect(region.get_by_role("button")).to_have_text(["查询导出状态", "核实恢复条件"])
    double(region, "核实恢复条件")
    expect(region.get_by_role("alert")).to_have_text(message + " 状态待核实，请手动查询；不会自动重试。")
    only_query(region)
    sequence = [("GET", url, None), ("POST", post, body(b, "check_recovery"))]
    assert export_calls(qa) == sequence

    qa.handlers["POST", post] = lambda r: r.fulfill(json=published(b))
    click(region, "查询导出状态")
    click(region, "核实恢复条件")
    expect(region.get_by_role("button", name="阅读最终报告")).to_be_visible()
    expect(region.get_by_role("button", name="恢复最终 HTML 导出")).to_have_count(0)
    assert export_calls(qa) == sequence * 2


@pytest.mark.parametrize("fault", ["ready_from_get", "check_with_receipt", "check_foreign_manifest"])
def test_recovery_ready_must_come_from_bound_check_without_receipt(qa, fault):
    b, post, url = urls(qa, qa.a)
    state = "recovery_ready" if fault == "ready_from_get" else "pending_verification"
    qa.handlers["GET", url] = lambda r: r.fulfill(json=dict(b, state=state, receipt=None))
    region = open_export(qa, qa.a)
    click(region, "查询导出状态")
    expected = [("GET", url, None)]
    if fault != "ready_from_get":
        reply = dict(b, state="recovery_ready", receipt=None)
        if fault == "check_with_receipt":
            reply["receipt"] = published(b)["receipt"]
        else:
            reply["manifest_hash"] = "0"*64
        qa.handlers["POST", post] = lambda r: r.fulfill(json=reply)
        click(region, "核实恢复条件")
        expected.append(("POST", post, body(b, "check_recovery")))
    expect(region.get_by_role("alert")).to_be_visible()
    only_query(region)
    assert export_calls(qa) == expected
