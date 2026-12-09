"""Network and external data-source diagnostics for Serendipity."""

from __future__ import annotations

import ipaddress
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


DEFAULT_PUBLIC_DNS = "223.5.5.5"
DEFAULT_TIMEOUT_SECONDS = 4.0

DATA_SOURCE_TARGETS = [
    {
        "source": "eastmoney",
        "name": "EastMoney sector API",
        "host": "push2.eastmoney.com",
        "url": "https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=1&po=1&np=1&fltt=2&invt=2&fid=f3&fs=m:90+t:3&fields=f12,f14,f3",
    },
    {
        "source": "eastmoney_delay",
        "name": "EastMoney delayed sector API",
        "host": "push2delay.eastmoney.com",
        "url": "https://push2delay.eastmoney.com/api/qt/clist/get?pn=1&pz=1&po=1&np=1&fltt=2&invt=2&fid=f3&fs=m:90+t:3&fields=f12,f14,f3",
    },
    {
        "source": "cls",
        "name": "CLS news",
        "host": "www.cls.cn",
        "url": "https://www.cls.cn/api/sw",
    },
    {
        "source": "ths",
        "name": "TongHuaShun sector page",
        "host": "q.10jqka.com.cn",
        "url": "https://q.10jqka.com.cn/",
    },
    {
        "source": "yahoo_finance",
        "name": "Yahoo Finance chart API",
        "host": "query1.finance.yahoo.com",
        "url": "https://query1.finance.yahoo.com/v8/finance/chart/NVDA?range=5d&interval=1d",
    },
]


@dataclass(frozen=True)
class DiagnosticTarget:
    source: str
    name: str
    host: str
    url: str


def _targets() -> list[DiagnosticTarget]:
    return [DiagnosticTarget(**item) for item in DATA_SOURCE_TARGETS]


def _truncate(value: Any, limit: int = 220) -> str:
    text = str(value or "").replace("\n", " ").strip()
    return text[:limit] + "..." if len(text) > limit else text


def _resolve_with_system(host: str, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        socket.setdefaulttimeout(timeout)
        rows = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        addresses = []
        for row in rows:
            address = row[4][0]
            if address not in addresses:
                addresses.append(address)
        return {
            "host": host,
            "resolver": "system",
            "status": "success" if addresses else "empty",
            "addresses": addresses[:5],
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "error": "",
        }
    except Exception as exc:
        return {
            "host": host,
            "resolver": "system",
            "status": "failed",
            "addresses": [],
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "error": _truncate(exc),
        }


def _resolve_with_nslookup(host: str, resolver: str, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            ["nslookup", host, resolver],
            capture_output=True,
            text=True,
            timeout=max(2.0, timeout + 1.0),
            encoding="utf-8",
            errors="replace",
        )
        output = (completed.stdout or "") + "\n" + (completed.stderr or "")
        addresses: list[str] = []
        for line in output.splitlines():
            stripped = line.strip()
            if not stripped or stripped.lower().startswith("address") and resolver in stripped:
                continue
            if stripped.startswith("Addresses:"):
                stripped = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("Address:"):
                stripped = stripped.split(":", 1)[1].strip()
            if stripped and any(ch.isdigit() for ch in stripped) and "#" not in stripped:
                for part in stripped.split():
                    candidate = part.strip("[],")
                    try:
                        ipaddress.ip_address(candidate)
                    except ValueError:
                        continue
                    if candidate not in addresses:
                        addresses.append(candidate)
        timed_out = "timed out" in output.lower() or "\u8d85\u65f6" in output
        status = "success" if addresses else "failed"
        return {
            "host": host,
            "resolver": resolver,
            "status": status,
            "addresses": addresses[:5],
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "error": "" if status == "success" else _truncate(output or f"nslookup exited {completed.returncode}"),
            "timed_out": timed_out,
        }
    except Exception as exc:
        return {
            "host": host,
            "resolver": resolver,
            "status": "failed",
            "addresses": [],
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "error": _truncate(exc),
            "timed_out": True,
        }


def _http_probe(url: str, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    started = time.perf_counter()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "SerendipityDiagnostics/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            sample = response.read(256)
            return {
                "url": url,
                "status": "success",
                "http_status": int(getattr(response, "status", 0) or 0),
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "bytes_sampled": len(sample or b""),
                "error": "",
            }
    except urllib.error.HTTPError as exc:
        return {
            "url": url,
            "status": "http_error",
            "http_status": int(getattr(exc, "code", 0) or 0),
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "bytes_sampled": 0,
            "error": _truncate(exc),
        }
    except Exception as exc:
        return {
            "url": url,
            "status": "failed",
            "http_status": 0,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "bytes_sampled": 0,
            "error": _truncate(exc),
        }


def _overall_status(dns_rows: list[dict[str, Any]], http_rows: list[dict[str, Any]]) -> tuple[str, str, list[str]]:
    system_by_host = {row["host"]: row for row in dns_rows if row.get("resolver") == "system"}
    public_by_host = {row["host"]: row for row in dns_rows if row.get("resolver") != "system"}
    system_failed = [host for host, row in system_by_host.items() if row.get("status") != "success"]
    public_success = [host for host, row in public_by_host.items() if row.get("status") == "success"]
    http_failed = [row for row in http_rows if row.get("status") != "success"]

    recommendations: list[str] = []
    if system_failed and public_success:
        recommendations.append("\u9ed8\u8ba4 DNS \u89e3\u6790\u5931\u8d25\u4f46\u516c\u5171 DNS \u53ef\u89e3\u6790\uff0c\u4f18\u5148\u68c0\u67e5\u516c\u53f8\u5185\u7f51\u3001VPN\u3001\u4ee3\u7406\u6216\u5b89\u5168\u7f51\u5173\u7684 DNS \u8bbe\u7f6e\u3002")
        recommendations.append("\u53ef\u4e34\u65f6\u5207\u6362\u5230 223.5.5.5 / 119.29.29.29 \u540e\u5237\u65b0 DNS\uff0c\u518d\u91cd\u8dd1\u4e00\u952e\u66f4\u65b0\u3002")
        status = "dns_issue"
        summary = "\u9ed8\u8ba4 DNS \u65e0\u6cd5\u7a33\u5b9a\u89e3\u6790\u5916\u90e8\u8d22\u7ecf\u6570\u636e\u6e90\uff0c\u7591\u4f3c\u516c\u53f8\u5185\u7f51\u6216 VPN DNS \u9650\u5236\u3002"
    elif system_failed:
        recommendations.append("\u9ed8\u8ba4 DNS \u65e0\u6cd5\u89e3\u6790\u5173\u952e\u57df\u540d\uff0c\u5148\u786e\u8ba4\u5f53\u524d\u7f51\u7edc\u662f\u5426\u5141\u8bb8\u8bbf\u95ee\u516c\u7f51 DNS \u548c\u8d22\u7ecf\u6570\u636e\u6e90\u3002")
        status = "dns_issue"
        summary = "\u9ed8\u8ba4 DNS \u89e3\u6790\u5931\u8d25\u3002"
    elif http_failed:
        recommendations.append("DNS \u53ef\u89e3\u6790\u4f46 HTTP \u8bbf\u95ee\u5931\u8d25\uff0c\u4f18\u5148\u68c0\u67e5\u4ee3\u7406\u8ba4\u8bc1\u3001\u516c\u53f8\u51fa\u53e3\u767d\u540d\u5355\u6216 TLS \u62e6\u622a\u3002")
        status = "http_issue"
        summary = "DNS \u6b63\u5e38\uff0c\u4f46\u90e8\u5206\u6570\u636e\u6e90 HTTP \u8bbf\u95ee\u5931\u8d25\u3002"
    else:
        recommendations.append("\u7f51\u7edc\u8fde\u901a\u6027\u6b63\u5e38\uff1b\u82e5\u6570\u636e\u4ecd\u4e3a\u7a7a\uff0c\u7ee7\u7eed\u68c0\u67e5\u63a5\u53e3\u5b57\u6bb5\u53d8\u66f4\u3001\u9650\u6d41\u6216\u6570\u636e\u6e90\u8fd4\u56de\u683c\u5f0f\u3002")
        status = "ok"
        summary = "\u5916\u90e8\u6570\u636e\u6e90\u57fa\u7840\u8fde\u901a\u6027\u6b63\u5e38\u3002"
    return status, summary, recommendations


def run_network_diagnostics(
    *,
    public_dns: str = DEFAULT_PUBLIC_DNS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    system_resolver: Callable[..., dict[str, Any]] = _resolve_with_system,
    public_resolver: Callable[..., dict[str, Any]] = _resolve_with_nslookup,
    http_probe: Callable[..., dict[str, Any]] = _http_probe,
) -> dict[str, Any]:
    """Run read-only DNS and HTTP diagnostics for external data sources."""

    dns_rows: list[dict[str, Any]] = []
    http_rows: list[dict[str, Any]] = []
    for target in _targets():
        system_dns = system_resolver(target.host, timeout=timeout)
        public_dns_row = public_resolver(target.host, public_dns, timeout=timeout)
        dns_rows.extend([
            {"source": target.source, "name": target.name, **system_dns},
            {"source": target.source, "name": target.name, **public_dns_row},
        ])
        http_result = http_probe(target.url, timeout=timeout)
        http_rows.append({"source": target.source, "name": target.name, "host": target.host, **http_result})

    status, summary, recommendations = _overall_status(dns_rows, http_rows)
    return {
        "status": status,
        "summary": summary,
        "public_dns": public_dns,
        "dns_rows": dns_rows,
        "http_rows": http_rows,
        "recommendations": recommendations,
    }
