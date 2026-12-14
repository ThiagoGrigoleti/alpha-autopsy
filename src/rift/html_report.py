"""Self-contained, zero-dependency static HTML report renderer for RIFT-Bench.

Supports:
- Campaign summary JSON (`summary.json`)
- Capture verification report JSON (`verify_capture` output)
- Minimized counterexample metadata JSON (`minimize_capture` metadata)
- Multi-engine native campaign bundles (e.g., M4.5 `m45_native_campaign.json`)

Produces static, offline HTML using only Python's standard library (`html.escape`).
No network requests, no external CDNs, no server or authentication layer.
"""

from __future__ import annotations

import html
import json
from typing import Any

_CSS = """
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
       margin: 24px auto; max-width: 1120px; padding: 0 18px; color: #1b2430; background: #fafbfc; line-height: 1.5; }
h1, h2, h3 { color: #0f172a; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.9em; }
code { background: #eef2f7; padding: 1px 5px; border-radius: 4px; }
pre { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 6px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; margin: 12px 0 20px; background: #fff; font-size: 0.92em; }
th, td { border: 1px solid #cbd5e1; padding: 7px 10px; text-align: left; vertical-align: top; }
th { background: #f1f5f9; font-weight: 600; }
.meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin: 14px 0; }
.card { background: #fff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px 14px; }
.card .label { font-size: 0.78em; text-transform: uppercase; letter-spacing: 0.04em; color: #475569; }
.card .value { font-size: 1.08em; font-weight: 600; word-break: break-all; margin-top: 3px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 12px; font-weight: 600; font-size: 0.82em; }
.b-PASS { background: #dcfce7; color: #166534; }
.b-FAIL { background: #fee2e2; color: #991b1b; }
.b-INCONCLUSIVE { background: #fef3c7; color: #92400e; }
.b-INCOMPARABLE { background: #e0e7ff; color: #3730a3; }
.b-OTHER { background: #e2e8f0; color: #334155; }
.muted { color: #64748b; font-size: 0.88em; }
""".strip()


def _e(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _badge(status: Any) -> str:
    s = str(status or "UNKNOWN")
    cls = s if s in {"PASS", "FAIL", "INCONCLUSIVE", "INCOMPARABLE"} else "OTHER"
    return f'<span class="badge b-{cls}">{_e(s)}</span>'


def _wrap_doc(title: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_e(title)}</title>\n"
        f"<style>\n{_CSS}\n</style>\n"
        "</head>\n<body>\n"
        f"{body}\n"
        '<p class="muted">Generated offline by RIFT-Bench static HTML reporter (zero external assets).</p>\n'
        "</body>\n</html>\n"
    )


def _render_campaign_html(data: dict[str, Any]) -> str:
    title = f"RIFT-Bench Campaign — {data['campaign_name']}"
    rt = data.get("runtime_metrics", {})
    cards = [
        ("Campaign", data["campaign_name"]),
        ("Seed Namespace", data.get("seed_namespace", "n/a")),
        (
            "Tasks Matched",
            (
                f"{data.get('matched_count', 0)} / {data.get('total_tasks', 0)} "
                f"(failures={data.get('failure_count', 0)}, "
                f"incorrect_conclusive={data.get('incorrect_conclusive_verdicts', 0)})"
            ),
        ),
        (
            "Runtime & Peak Memory",
            f"{rt.get('elapsed_sec', 'n/a')} s | {rt.get('peak_traced_memory_mib', 'n/a')} MiB (workers={rt.get('workers', 'n/a')})",
        ),
        ("Config SHA-256", data.get("config_sha256", "n/a")),
        ("Implementation SHA-256", data.get("implementation_sha256", "n/a")),
        ("Canonical Results SHA-256", data.get("canonical_results_sha256", "n/a")),
        (
            "Runtime Environment",
            f"rift {data.get('tool_version', 'n/a')} | Python {data.get('python_version', 'n/a')} ({data.get('system', 'n/a')})",
        ),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{_e(k)}</div><div class="value">{_e(v)}</div></div>'
        for k, v in cards
    )

    rows = []
    for cname, cs in sorted(data.get("cohorts", {}).items()):
        verdicts = " ".join(
            f"{_badge(k)} {v}"
            for k, v in sorted(cs.get("observed_verdicts", {}).items())
        )
        rows.append(
            "<tr>"
            f"<td><code>{_e(cname)}</code></td>"
            f"<td><code>{_e(cs.get('type'))}</code></td>"
            f"<td>{_e(cs.get('executed'))}</td>"
            f"<td>{_e(cs.get('matched'))}</td>"
            f"<td>{_e(cs.get('mismatched'))}</td>"
            f"<td>{_e(cs.get('skipped_precondition', 0))}</td>"
            f"<td>{verdicts}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr>"
        "<th>Cohort</th><th>Type</th><th>Executed</th><th>Matched</th>"
        "<th>Mismatched</th><th>Skipped</th><th>Observed Verdicts</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )
    body = (
        f"<h1>RIFT-Bench Campaign Report: <code>{_e(data['campaign_name'])}</code></h1>\n"
        f'<div class="meta-grid">{cards_html}</div>\n'
        "<h2>Cohort Coverage &amp; Verdicts</h2>\n"
        f"{table}"
    )
    return _wrap_doc(title, body)


def _render_verify_html(data: dict[str, Any]) -> str:
    title = f"RIFT-Bench Verification — {data.get('status', 'UNKNOWN')}"
    cards = [
        ("Overall Status", data.get("status", "UNKNOWN")),
        (
            "Engine",
            f"{data.get('engine', 'n/a')} {data.get('engine_version', '')}".strip(),
        ),
        ("Trace SHA-256", data.get("trace_sha256", "n/a")),
        ("Reason", data.get("reason", "")),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{_e(k)}</div><div class="value">{_e(v)}</div></div>'
        for k, v in cards
    )
    sections: list[str] = [
        f"<h1>RIFT-Bench Verification Report {_badge(data.get('status'))}</h1>",
        f'<div class="meta-grid">{cards_html}</div>',
        "<h2>Scenario Breakdown &amp; Native-vs-Expected Checkpoints</h2>",
    ]
    for sname, sc in sorted(data.get("scenarios", {}).items()):
        sections.append(f"<h3><code>{_e(sname)}</code> {_badge(sc.get('status'))}</h3>")
        sections.append(f"<p><strong>Reason:</strong> {_e(sc.get('reason'))}</p>")
        findings = sc.get("findings") or []
        if findings:
            frows = []
            for f in findings:
                frows.append(
                    "<tr>"
                    f"<td><code>{_e(f.get('checkpoint'))}</code></td>"
                    f"<td><code>{_e(f.get('field'))}</code></td>"
                    f"<td><code>{_e(f.get('expected'))}</code></td>"
                    f"<td><code>{_e(f.get('actual'))}</code></td>"
                    f"<td><code>{_e(f.get('diff'))}</code></td>"
                    "</tr>"
                )
            sections.append(
                "<p><strong>Earliest Failing Checkpoints / Findings:</strong></p>"
                "<table><thead><tr><th>Checkpoint</th><th>Field</th><th>Expected (Oracle)</th>"
                f"<th>Actual (Engine)</th><th>Diff</th></tr></thead><tbody>{''.join(frows)}</tbody></table>"
            )
    return _wrap_doc(title, "\n".join(sections))


def _render_minimizer_html(data: dict[str, Any]) -> str:
    title = f"RIFT-Bench Minimized Counterexample — {data.get('scenario', 'unknown')}"
    cards = [
        ("Scenario", data.get("scenario", "n/a")),
        ("Preservation Mode", data.get("mode", "discrepancy")),
        (
            "Record Reduction",
            (
                f"{data.get('original_record_count')} -> {data.get('reduced_record_count')} "
                f"({round(float(data.get('reduction_ratio', 0.0)) * 100, 2)}%)"
            ),
        ),
        ("Verifier Evaluations", data.get("verifier_evaluations", "n/a")),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{_e(k)}</div><div class="value">{_e(v)}</div></div>'
        for k, v in cards
    )
    sig_json = json.dumps(data.get("preserved_signature", {}), indent=2, sort_keys=True)
    body = (
        f"<h1>Minimized Counterexample: <code>{_e(data.get('scenario', 'run'))}</code></h1>\n"
        f'<div class="meta-grid">{cards_html}</div>\n'
        "<h2>Preserved Structured Signature</h2>\n"
        f"<pre>{_e(sig_json)}</pre>"
    )
    return _wrap_doc(title, body)


def _render_native_campaign_html(data: dict[str, Any]) -> str:
    title = "RIFT-Bench Multi-Engine Native Campaign Comparison"
    eng_rows = []
    for ename, info in sorted(data.get("engines", {}).items()):
        triage_map = info.get("triage_distribution") or info.get("triage_counts") or {}
        verdict_map = (
            info.get("verdict_distribution") or info.get("verdict_counts") or {}
        )
        triage = ", ".join(f"{k}={v}" for k, v in sorted(triage_map.items()))
        verdicts = " ".join(f"{_badge(k)} {v}" for k, v in sorted(verdict_map.items()))
        identical = info.get(
            "cross_process_capture_identical", info.get("cross_process_identical")
        )
        eng_rows.append(
            "<tr>"
            f"<td><code>{_e(ename)}</code></td>"
            f"<td><code>{_e(info.get('version'))}</code></td>"
            f"<td>{_e(info.get('unique_scenarios'))}</td>"
            f"<td>{_e(identical)}</td>"
            f"<td>{verdicts}</td>"
            f"<td>{_e(triage)}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr>"
        "<th>Engine</th><th>Version</th><th>Unique Scenarios</th>"
        "<th>Cross-Process Byte-Identical</th><th>Verdicts</th><th>Defect-Triage Taxonomy</th>"
        f"</tr></thead><tbody>{''.join(eng_rows)}</tbody></table>"
    )
    cards = [
        ("Total Unique Native Scenarios", data.get("total_unique_scenarios", "n/a")),
        ("Total Native Executions", data.get("total_native_executions", "n/a")),
        ("Cross-Process Identical", data.get("all_cross_process_identical", "n/a")),
        ("Git Commit", data.get("git_commit", "n/a")),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{_e(k)}</div><div class="value">{_e(v)}</div></div>'
        for k, v in cards
    )
    body = (
        "<h1>RIFT-Bench Multi-Engine Native Adversarial Comparison</h1>\n"
        f'<div class="meta-grid">{cards_html}</div>\n'
        "<h2>Engine Comparison Matrix</h2>\n"
        f"{table}"
    )
    return _wrap_doc(title, body)


def render_html_report(data: dict[str, Any]) -> str:
    """Render any supported RIFT-Bench JSON artifact into self-contained static HTML."""
    if "campaign_name" in data:
        return _render_campaign_html(data)
    if "scenarios" in data and isinstance(data["scenarios"], dict):
        return _render_verify_html(data)
    if "preserved_signature" in data:
        return _render_minimizer_html(data)
    if "engines" in data and isinstance(data["engines"], dict):
        return _render_native_campaign_html(data)
    title = f"RIFT-Bench Report — {data.get('status', 'JSON')}"
    body = (
        f"<h1>RIFT-Bench Report {_badge(data.get('status', 'INFO'))}</h1>\n"
        f"<pre>{_e(json.dumps(data, indent=2, sort_keys=True))}</pre>"
    )
    return _wrap_doc(title, body)
