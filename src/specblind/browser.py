"""Predict-First Zero-Server HTML/JS Reviewer: researchers predict protocol intent BEFORE script output reveals."""
from __future__ import annotations

import json
from typing import Any, Dict, List


def _select_informative_probes(
    observed_ledger: Dict[str, Any],
    reconciliation_report: Dict[str, Any],
    max_probes: int = 8,
) -> List[Dict[str, Any]]:
    selected: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    for finding in reconciliation_report.get("findings", []):
        for ce in finding.get("counterexamples", [])[:2]:
            if ce["probe_id"] not in seen_ids:
                seen_ids.add(ce["probe_id"])
                selected.append(
                    {
                        "probe_id": ce["probe_id"],
                        "inputs": ce["inputs"],
                        "observed_verdict": ce["observed_verdict"],
                        "observed_detail": ce["observed_detail"],
                        "linked_condition_id": finding["condition_id"],
                        "protocol_expected": finding["expected"],
                        "is_violation": True,
                    }
                )
            if len(selected) >= max_probes:
                return selected

    for obs in observed_ledger.get("probe_observations", []):
        if obs["probe_id"] not in seen_ids:
            seen_ids.add(obs["probe_id"])
            selected.append(
                {
                    "probe_id": obs["probe_id"],
                    "inputs": obs["inputs"],
                    "observed_verdict": obs["observed_verdict"],
                    "observed_detail": obs["observed_detail"],
                    "linked_condition_id": None,
                    "protocol_expected": None,
                    "is_violation": False,
                }
            )
        if len(selected) >= max_probes:
            break
    return selected


def render_behavior_first_html(
    observed_ledger: Dict[str, Any],
    reconciliation_report: Dict[str, Any],
) -> str:
    """Renders a single-file, zero-server HTML/JS Predict-First review screen (eliminating output anchoring)."""
    probes = _select_informative_probes(observed_ledger, reconciliation_report)
    probes_json = json.dumps(probes, ensure_ascii=False)
    report_json = json.dumps(reconciliation_report, ensure_ascii=False)
    seal = observed_ledger.get("stage1_seal_sha256", "")
    script_name = observed_ledger.get("script_name", "script.py")
    mode = observed_ledger.get("mode", "row_filter")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SpecBlind Predict-First Script Review — {script_name}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px; line-height: 1.5; }}
  .wrap {{ max-width: 920px; margin: 0 auto; }}
  .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 20px 24px; margin-bottom: 18px; }}
  h1 {{ font-size: 1.3rem; margin: 0 0 6px; }}
  h2 {{ font-size: 1.05rem; margin: 0 0 10px; color: #1e3a8a; }}
  .meta {{ font-size: 0.82rem; color: #475569; font-family: monospace; word-break: break-all; }}
  .probe-row {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; margin-bottom: 10px; background: #fcfdff; }}
  .btns {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }}
  button {{ padding: 7px 13px; border-radius: 6px; border: 1px solid #94a3b8; background: #fff; cursor: pointer; font-weight: 600; font-size: 0.84rem; }}
  button.sel-ok {{ background: #dbeafe; border-color: #1d4ed8; color: #1e3a8a; }}
  button.primary {{ background: #1d4ed8; border-color: #1d4ed8; color: #fff; padding: 9px 16px; }}
  button.primary:disabled {{ opacity: 0.45; cursor: not-allowed; }}
  .badge-viol {{ display: inline-block; background: #fee2e2; color: #991b1b; padding: 2px 8px; border-radius: 99px; font-size: 0.76rem; font-weight: 700; }}
  .badge-ok {{ display: inline-block; background: #dcfce7; color: #166534; padding: 2px 8px; border-radius: 99px; font-size: 0.76rem; font-weight: 700; }}
  .reveal-box {{ margin-top: 8px; padding: 8px 10px; border-radius: 6px; background: #f1f5f9; font-size: 0.88rem; }}
  code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 0.85rem; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>SpecBlind Predict-First Research Script Review</h1>
    <div class="meta">Target Script: {script_name} | Mode: {mode} | Stage-1 Seal: {seal}</div>
    <p style="margin:8px 0 0;font-size:0.92rem;"><strong>Step 1 (Script Output Hidden to Prevent Anchoring):</strong> For each synthetic edge row below, record what your study protocol <em>should</em> do. Your script's actual runtime output and the Condition Card reconciliation unlock only after all predictions are locked.</p>
  </div>

  <div class="card" id="stage1Card">
    <h2>Step 1 — Predict Expected Scientific Outcome on Edge Rows</h2>
    <div id="probeList"></div>
    <button class="primary" id="unlockBtn" disabled onclick="unlockStage2()">Lock Step-1 Predictions &amp; Reveal Script Output + Condition Diff</button>
  </div>

  <div class="card" id="stage2Card" style="display:none;">
    <h2>Step 2 — Unlocked Script Behavior vs. Condition Card Reconciliation</h2>
    <div id="diffList"></div>
    <button class="primary" onclick="downloadAuditLog()" style="margin-top:12px;">Download Signed Replication Audit JSON</button>
  </div>
</div>

<script>
const PROBES = {probes_json};
const REPORT = {report_json};
const predictions = {{}};
let lockedAt = null;

function renderProbes() {{
  const box = document.getElementById('probeList');
  box.innerHTML = '';
  PROBES.forEach(p => {{
    const pred = predictions[p.probe_id] || '';
    const outStr = p.observed_detail !== null && p.observed_detail !== undefined
      ? `${{p.observed_verdict}} (${{JSON.stringify(p.observed_detail)}})`
      : p.observed_verdict;
    const revealHtml = lockedAt
      ? `<div class="reveal-box">Actual script output: <strong><code>${{outStr}}</code></strong> ${{p.is_violation ? '<span class="badge-viol">PROTOCOL MISMATCH</span>' : '<span class="badge-ok">ALIGNED</span>'}}</div>`
      : '';
    const div = document.createElement('div');
    div.className = 'probe-row';
    div.innerHTML = `
      <div><strong>${{p.probe_id}}</strong> — Edge Inputs: <code>${{JSON.stringify(p.inputs)}}</code></div>
      <div class="btns">
        <button class="${{pred === 'INCLUDED' ? 'sel-ok' : ''}}" ${{lockedAt ? 'disabled' : ''}} onclick="mark('${{p.probe_id}}','INCLUDED')">Should INCLUDE / Valid</button>
        <button class="${{pred === 'EXCLUDED' ? 'sel-ok' : ''}}" ${{lockedAt ? 'disabled' : ''}} onclick="mark('${{p.probe_id}}','EXCLUDED')">Should EXCLUDE</button>
        <button class="${{pred === 'MISSING_GATE' ? 'sel-ok' : ''}}" ${{lockedAt ? 'disabled' : ''}} onclick="mark('${{p.probe_id}}','MISSING_GATE')">Should Flag Missing Provenance</button>
      </div>
      ${{revealHtml}}`;
    box.appendChild(div);
  }});
  document.getElementById('unlockBtn').disabled = Boolean(lockedAt) || (Object.keys(predictions).length < PROBES.length);
}}

function mark(id, val) {{
  if (lockedAt) return;
  predictions[id] = val;
  renderProbes();
}}

function unlockStage2() {{
  lockedAt = new Date().toISOString();
  renderProbes();
  document.getElementById('stage2Card').style.display = 'block';
  const dl = document.getElementById('diffList');
  dl.innerHTML = REPORT.findings.map(f => {{
    const badge = f.status === 'VIOLATED'
      ? `<span class="badge-viol">${{f.failure_class}} (${{f.structural_distance}})</span>`
      : `<span class="badge-ok">${{f.status}} (${{f.structural_distance}})</span>`;
    return `<div class="probe-row"><div><strong>${{f.condition_id}}</strong> ${{badge}}</div><div style="margin-top:4px;font-size:0.9rem;">${{f.description}}</div></div>`;
  }}).join('');
}}

function downloadAuditLog() {{
  const payload = {{
    specblind_version: "0.1.0",
    stage1_seal_sha256: REPORT.stage1_seal_sha256,
    human_stage1_locked_at_utc: lockedAt,
    human_edge_row_predictions: predictions,
    reconciliation_summary: REPORT,
  }};
  const blob = new Blob([JSON.stringify(payload, null, 2)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'specblind_verification_record.json';
  a.click();
}}

renderProbes();
</script>
</body>
</html>
"""
