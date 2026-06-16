#!/usr/bin/env python3
"""
GA INDICATORS — TOC interactive diagram generator
==================================================
Builds a self-contained HTML force-directed graph per country, showing
how each country's indicators contribute to the GA Results Framework.

Visual model:
  • REF nodes (15 max)        — GA Reference indicators the country addresses
  • Tier 1 Anchor nodes        — linked to their REF (thick green edge)
  • Tier 2 Contributor nodes   — linked to their anchor Candidate (amber edge)
  • Tier 3 Enabling nodes      — float in their own cluster (no edges to REF)
  • Tier 0 Unclassified nodes  — separate cluster

Proximity = TOC relationship.  Click a node for details. Filter by tier or REF.

USAGE
-----
    # One country:
    python3 ga_toc_diagram.py <csv_path> --country "Bosnia and Herzegovina"

    # All countries (one HTML per country):
    python3 ga_toc_diagram.py <csv_path> --all

Outputs to /mnt/user-data/outputs/  (or --out <dir>).
"""
from __future__ import annotations
import argparse, csv, json, os, re, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# REFERENCE DATA
# ─────────────────────────────────────────────────────────────────────────────
REF_UUID_TO_NAME = {
    "3099a11442578120b595ef607d2f66bc": "REF-DECENT-JOBS-CREATED",
    "3099a114425781bf8414c193d5596375": "REF-POLICIES-ADOPTED",
    "3099a114425781de955bc5577630d607": "REF-POLICIES-IMPLEMENTED",
    "3099a114425781e0b559e8d303859460": "REF-EFFECTIVE-COVERAGE",
    "3099a114425781c9a780e890165de5dd": "REF-LEGAL-COVERAGE-EXPANSION",
    "3099a114425781939a04e559fcc55069": "REF-FORMALIZATION-RATE",
    "3099a114425781cab301eb8378f57514": "REF-SP-SPENDING",
    "3099a11442578156adc9d745153fba6f": "REF-SKILLS-BENEFICIARIES",
    "3099a114425781eaa4d8e23c08f10d90": "REF-TRACK-SP-SPENDING",
    "3099a1144257818c8c6ecf8cf25e815f": "REF-EMPLOYMENT-SPENDING",
    "3099a114425781e2a4c7ff84f1483529": "REF-REGISTERED-ENTERPRISES",
    "3099a114425781e09ba7ca08d6e33084": "REF-BENEFIT-ADEQUACY",
    "3099a114425781bb8626e883358c8e76": "REF-SS-CONTRIBUTIONS-SHARE",
    "3099a1144257812ba734df629335eec2": "REF-ODA-SP-EMPLOYMENT",
    "3099a1144257810cbb27f6ec93b694c1": "REF-TRACK-EMPLOYMENT-SPENDING",
}
# Canonical GA TOC structure (Sept 2024 Theory of Change & Results Framework — Figure 4)
# Each REF is mapped to one of 3 categories; IMPACT is further subdivided into 3 themes.
REF_TOC = {
    # IMPACT ON PEOPLE & ENTERPRISES
    "REF-DECENT-JOBS-CREATED":       ("IMPACT",    "Jobs"),
    "REF-FORMALIZATION-RATE":        ("IMPACT",    "Jobs"),
    "REF-REGISTERED-ENTERPRISES":    ("IMPACT",    "Jobs"),
    "REF-SKILLS-BENEFICIARIES":      ("IMPACT",    "Skills"),
    "REF-LEGAL-COVERAGE-EXPANSION":  ("IMPACT",    "SocialProtection"),
    "REF-BENEFIT-ADEQUACY":          ("IMPACT",    "SocialProtection"),
    "REF-EFFECTIVE-COVERAGE":        ("IMPACT",    "SocialProtection"),
    # POLICY / INSTITUTIONAL CHANGES
    "REF-POLICIES-ADOPTED":          ("POLICY",    None),
    "REF-POLICIES-IMPLEMENTED":      ("POLICY",    None),
    # IMPROVED FINANCING
    "REF-SP-SPENDING":               ("FINANCING", None),
    "REF-EMPLOYMENT-SPENDING":       ("FINANCING", None),
    "REF-SS-CONTRIBUTIONS-SHARE":    ("FINANCING", None),
    "REF-ODA-SP-EMPLOYMENT":         ("FINANCING", None),
    "REF-TRACK-SP-SPENDING":         ("FINANCING", None),
    "REF-TRACK-EMPLOYMENT-SPENDING": ("FINANCING", None),
}

# Relative positions inside the canvas viewbox (0..1)
# Top band: IMPACT (y 0.10–0.42) with 3 sub-clusters by x
# Bottom-left: POLICY (x 0.06–0.46, y 0.62–0.92)
# Bottom-right: FINANCING (x 0.54–0.94, y 0.62–0.92)
REF_LAYOUT = {
    # Jobs sub-cluster (left third of Impact)
    "REF-DECENT-JOBS-CREATED":       (0.16, 0.20),
    "REF-FORMALIZATION-RATE":        (0.24, 0.32),
    "REF-REGISTERED-ENTERPRISES":    (0.12, 0.34),
    # Skills sub-cluster (middle of Impact)
    "REF-SKILLS-BENEFICIARIES":      (0.50, 0.26),
    # Social Protection sub-cluster (right third of Impact)
    "REF-LEGAL-COVERAGE-EXPANSION":  (0.75, 0.20),
    "REF-BENEFIT-ADEQUACY":          (0.88, 0.30),
    "REF-EFFECTIVE-COVERAGE":        (0.72, 0.36),
    # Policy column (bottom-left)
    "REF-POLICIES-ADOPTED":          (0.18, 0.72),
    "REF-POLICIES-IMPLEMENTED":      (0.32, 0.82),
    # Financing column (bottom-right)
    "REF-SP-SPENDING":               (0.60, 0.68),
    "REF-EMPLOYMENT-SPENDING":       (0.74, 0.66),
    "REF-SS-CONTRIBUTIONS-SHARE":    (0.86, 0.72),
    "REF-ODA-SP-EMPLOYMENT":         (0.58, 0.82),
    "REF-TRACK-SP-SPENDING":         (0.72, 0.86),
    "REF-TRACK-EMPLOYMENT-SPENDING": (0.88, 0.84),
}

REF_LABEL = {
    "REF-SKILLS-BENEFICIARIES":      "People with new skills",
    "REF-EFFECTIVE-COVERAGE":        "Effective SP coverage",
    "REF-LEGAL-COVERAGE-EXPANSION":  "Legal coverage expansion",
    "REF-DECENT-JOBS-CREATED":       "Decent jobs created",
    "REF-BENEFIT-ADEQUACY":          "Improved benefits",
    "REF-POLICIES-ADOPTED":          "Policies adopted",
    "REF-POLICIES-IMPLEMENTED":      "Policies implemented",
    "REF-FORMALIZATION-RATE":        "Formalisation rate",
    "REF-REGISTERED-ENTERPRISES":    "Registered enterprises",
    "REF-SP-SPENDING":               "SP spending",
    "REF-EMPLOYMENT-SPENDING":       "Employment spending",
    "REF-SS-CONTRIBUTIONS-SHARE":    "SS contributions",
    "REF-ODA-SP-EMPLOYMENT":         "ODA mobilised",
    "REF-TRACK-SP-SPENDING":         "Tracks SP spending",
    "REF-TRACK-EMPLOYMENT-SPENDING": "Tracks employment spending",
}

ID_PREFIX_TO_COUNTRY = {
    "COL-": "Colombia", "ALB-": "Albania", "MWI-": "Malawi", "BTN-": "Bhutan",
    "KHM-": "Cambodia", "UZB-": "Uzbekistan", "NAM-": "Namibia", "NPL-": "Nepal",
    "Nepal-": "Nepal", "ZWE-": "Zimbabwe", "LKA-": "Sri Lanka", "Sri Lanka-": "Sri Lanka",
    "SYR-": "Syria", "Syria-": "Syria", "BIH-": "Bosnia and Herzegovina",
    "BWA-": "Botswana", "GTM-": "Guatemala", "TUN-": "Tunisia",
    "COD-": "Democratic Republic of Congo", "DRC-": "Democratic Republic of Congo",
    "HTI-": "Haiti", "GEO-": "Georgia", "PSE-": "Palestine", "JOR-": "Jordan",
    "RWA-": "Rwanda", "KEN-": "Kenya", "IDN-": "Indonesia",
    "PRY-": "Paraguay", "Paraguay-": "Paraguay",
    "VNM-": "Viet Nam", "PHL-": "Philippines", "SEN-": "Senegal", "CPV-": "Cabo Verde",
}

# ─────────────────────────────────────────────────────────────────────────────
# DATA HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def clean_country(s):
    if not s: return ""
    m = re.match(r"^([^(]+?)\s*\(", s)
    return (m.group(1).strip() if m else s).strip()

def infer_country_from_id(ind_id):
    if not ind_id: return ""
    for prefix, c in ID_PREFIX_TO_COUNTRY.items():
        if ind_id.startswith(prefix): return c
    return ""

def parse_num(s):
    if s is None: return None
    s = str(s).strip()
    if not s or s.lower() in ("n/a","na","-","tbd","tba","pending"): return None
    s = s.replace(",","").replace(" ","")
    if s.endswith("%"):
        try: return float(s[:-1])
        except ValueError: return None
    try: return float(s)
    except ValueError: return None

def resolve_ref(ref_field):
    """Returns ('ref', REF_NAME) or ('candidate_id', 'BIH-...') or (None, None)."""
    if not ref_field:
        return (None, None)
    # First try REF UUID
    uuids = re.findall(r"[0-9a-f]{32}", ref_field.lower())
    for u in uuids:
        if u in REF_UUID_TO_NAME:
            return ("ref", REF_UUID_TO_NAME[u])
    # Try REF-* text
    m = re.search(r"REF-[A-Z\-]+", ref_field)
    if m:
        return ("ref", m.group(0))
    # Try Indicator ID text (like 'BIH-MPRODOC-IND-OP-03 (...)')
    m = re.match(r"^\s*([A-Za-z][A-Za-z0-9\-\.\s]+?)\s*\(", ref_field)
    if m:
        cand = m.group(1).strip()
        if len(cand) >= 3:
            return ("candidate_id", cand)
    return (None, None)


def load_country(csv_path, country):
    """Returns dict {indicators: [...], stats: {...}}"""
    indicators = []
    with open(csv_path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            rt = (row.get("Record Type") or "").strip()
            if rt not in ("Candidate", "Official"): continue

            ind_id = (row.get("Indicator ID") or "").strip()
            ctry = clean_country(row.get("Country", ""))
            if not ctry:
                ctry = infer_country_from_id(ind_id)
            if ctry != country: continue

            kind, target = resolve_ref(row.get("\U0001f4d6 Indicator Reference", ""))
            tier = (row.get("Classification Tier") or "").strip()

            indicators.append({
                "id":       ind_id,
                "name":     (row.get("Indicator Name") or "").strip(),
                "category": (row.get("Indicator Category") or "").strip(),
                "level":    (row.get("Indicator Level") or "").strip(),
                "unit":     (row.get("Unit") or "").strip(),
                "baseline": parse_num(row.get("Baseline Value")),
                "target":   parse_num(row.get("Target Value")),
                "current":  parse_num(row.get("Current Value")),
                "baseline_period": (row.get("Baseline Period") or "").strip(),
                "tier":     tier,
                "notes":    (row.get("Validation Notes") or "").strip(),
                "ref_kind":   kind,    # "ref" | "candidate_id" | None
                "ref_target": target,  # REF name OR candidate ID
            })
    return indicators


def build_graph(indicators, country):
    """Builds nodes and links for D3.js force layout."""
    nodes, links = [], []

    # 1. REF nodes (one per distinct REF referenced)
    refs_used = sorted({i["ref_target"] for i in indicators
                        if i["ref_kind"] == "ref" and i["ref_target"]})
    for ref in refs_used:
        cat, sub = REF_TOC.get(ref, (None, None))
        lx, ly = REF_LAYOUT.get(ref, (0.5, 0.5))
        nodes.append({
            "id":       ref,
            "type":     "REF",
            "label":    REF_LABEL.get(ref, ref),
            "ref":      ref,
            "toc_cat":  cat,
            "toc_sub":  sub,
            "layout_x": lx,
            "layout_y": ly,
            "tooltip":  f"GA Results Framework indicator\n{REF_LABEL.get(ref, ref)}",
        })

    # 2. Indicator nodes
    index_by_id = {}
    for ind in indicators:
        node_id = f"IND::{ind['id']}"
        # Build a short label keyword (max ~22 chars) from the indicator name
        short = (ind["name"] or "").strip()
        short = re.sub(r"^(Number|Share|Percentage|Proportion|Rate|Annual|Amount)\s+(of|in)\s+",
                       "", short, flags=re.I)
        short = re.sub(r"\s+", " ", short)
        if len(short) > 28:
            short = short[:26].rsplit(" ", 1)[0] + "…"
        node = {
            "id":       node_id,
            "indID":    ind["id"],
            "type":     ind["tier"] or "Unclassified",
            "label":    ind["id"],
            "short":    short,
            "name":     ind["name"],
            "category": ind["category"],
            "level":    ind["level"],
            "unit":     ind["unit"],
            "baseline": ind["baseline"],
            "target":   ind["target"],
            "current":  ind["current"],
            "baseline_period": ind["baseline_period"],
            "notes":    ind["notes"],
            "ref":      ind["ref_target"] if ind["ref_kind"] == "ref" else None,
        }
        nodes.append(node)
        index_by_id[ind["id"]] = node_id

    # 3. Links: T1 → REF
    for ind in indicators:
        if ind["tier"] == "Tier 1 Anchor" and ind["ref_kind"] == "ref" and ind["ref_target"]:
            links.append({
                "source": f"IND::{ind['id']}",
                "target": ind["ref_target"],
                "kind":   "anchor-to-ref",
            })

    # 4. Links: T2 → T1 anchor (via candidate_id reference)
    for ind in indicators:
        if ind["tier"] == "Tier 2 Contributor" and ind["ref_kind"] == "candidate_id":
            tgt = index_by_id.get(ind["ref_target"])
            if tgt:
                links.append({
                    "source": f"IND::{ind['id']}",
                    "target": tgt,
                    "kind":   "contributor-to-anchor",
                })

    # Stats
    stats = {
        "country":     country,
        "n_total":     len(indicators),
        "n_anchors":   sum(1 for i in indicators if i["tier"] == "Tier 1 Anchor"),
        "n_contributors": sum(1 for i in indicators if i["tier"] == "Tier 2 Contributor"),
        "n_enabling":  sum(1 for i in indicators if i["tier"] == "Tier 3 Enabling"),
        "n_unclassif": sum(1 for i in indicators if i["tier"] == "Tier 0 Unclassified"),
        "refs_used":   refs_used,
    }
    return {"nodes": nodes, "links": links, "stats": stats}


# ─────────────────────────────────────────────────────────────────────────────
# HTML TEMPLATE
# ─────────────────────────────────────────────────────────────────────────────
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>GA TOC — {country}</title>
<script src="https://cdn.jsdelivr.net/npm/d3@7"></script>
<style>
  :root {{
    --ga-orange:  #f25924;
    --ga-blue:    #68a2b9;
    --ga-green:   #a8ad00;
    --ga-dark:    #262626;
    --ga-gray:    #f5f5f5;
    --ga-gray-2:  #d9d9d9;
    --t1:         #006B54;
    --t2:         #E0A030;
    --t3:         #5B2D8E;
    --t0:         #B00020;
    --ref:        #f25924;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: 'Calibri', 'Segoe UI', system-ui, sans-serif;
    margin: 0;
    background: #fff;
    color: var(--ga-dark);
  }}
  header {{
    background: var(--ga-orange);
    color: #fff;
    padding: 18px 28px;
  }}
  header h1 {{
    margin: 0;
    font-size: 18px;
    font-weight: 300;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }}
  header h1 b {{
    font-weight: 700;
    letter-spacing: 0.06em;
  }}
  header .sub {{
    margin-top: 4px;
    font-size: 22px;
    font-weight: 600;
  }}
  header .meta {{
    margin-top: 6px;
    font-size: 12px;
    opacity: 0.9;
  }}
  main {{
    display: grid;
    grid-template-columns: 1fr 320px;
    gap: 0;
    height: calc(100vh - 86px);
  }}
  #canvas-wrap {{
    position: relative;
    background:
      radial-gradient(ellipse at top right, rgba(242,89,36,0.04), transparent 60%),
      radial-gradient(ellipse at bottom left, rgba(104,162,185,0.04), transparent 60%);
    overflow: hidden;
  }}
  svg {{ width: 100%; height: 100%; display: block; }}
  aside {{
    background: var(--ga-gray);
    border-left: 1px solid var(--ga-gray-2);
    padding: 18px;
    overflow-y: auto;
    font-size: 13px;
  }}
  aside h3 {{
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--ga-dark);
    margin: 20px 0 8px;
    border-bottom: 2px solid var(--ga-orange);
    padding-bottom: 4px;
  }}
  aside h3:first-of-type {{ margin-top: 0; }}
  .legend-row {{
    display: flex; align-items: center; gap: 10px;
    padding: 4px 0;
    cursor: pointer;
    user-select: none;
  }}
  .legend-row.muted {{ opacity: 0.3; }}
  .swatch {{
    width: 16px; height: 16px;
    border-radius: 50%;
    flex-shrink: 0;
    border: 2px solid #fff;
    box-shadow: 0 0 0 1px var(--ga-gray-2);
  }}
  .swatch.ref       {{ background: var(--ref); border-radius: 4px; width: 18px; height: 18px; }}
  .swatch.t1        {{ background: var(--t1); }}
  .swatch.t2        {{ background: var(--t2); }}
  .swatch.t3        {{ background: var(--t3); }}
  .swatch.t0        {{ background: var(--t0); }}
  .legend-count {{ margin-left: auto; color: #666; font-size: 11px; }}
  #ref-filter {{
    width: 100%;
    padding: 6px 8px;
    border: 1px solid var(--ga-gray-2);
    border-radius: 4px;
    background: #fff;
    font-size: 13px;
    font-family: inherit;
  }}
  .stats {{
    background: #fff;
    border-radius: 6px;
    padding: 10px 12px;
    font-size: 12px;
    line-height: 1.6;
    border-left: 4px solid var(--ga-orange);
  }}
  .stats .num {{ font-weight: 700; color: var(--ga-orange); font-size: 14px; }}
  #details {{
    background: #fff;
    border-radius: 6px;
    padding: 14px;
    margin-top: 8px;
    border-left: 4px solid var(--ga-gray-2);
    font-size: 12px;
    line-height: 1.5;
  }}
  #details.active {{ border-left-color: var(--ga-orange); }}
  #details .placeholder {{ color: #999; font-style: italic; }}
  #details .label {{
    font-weight: 700; font-size: 10px; text-transform: uppercase;
    letter-spacing: 0.06em; color: #666;
    margin-top: 8px;
  }}
  #details .label:first-child {{ margin-top: 0; }}
  #details .ind-id {{
    font-family: 'SF Mono', Consolas, monospace;
    background: var(--ga-gray);
    padding: 2px 6px;
    border-radius: 3px;
    font-size: 11px;
    display: inline-block;
    margin-top: 2px;
  }}
  #details .ind-name {{
    font-weight: 600;
    margin: 4px 0 2px;
    font-size: 13px;
  }}
  #details .values {{
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    gap: 6px;
    margin-top: 6px;
  }}
  #details .values > div {{
    background: var(--ga-gray);
    padding: 6px;
    border-radius: 4px;
    text-align: center;
  }}
  #details .values .v-num {{
    font-weight: 700;
    font-size: 13px;
    color: var(--ga-dark);
  }}
  #details .values .v-lbl {{
    font-size: 9px;
    text-transform: uppercase;
    color: #666;
    margin-top: 2px;
  }}
  #details .notes {{
    font-size: 11px;
    color: #555;
    background: #fafafa;
    padding: 6px 8px;
    border-radius: 3px;
    margin-top: 4px;
    line-height: 1.4;
    max-height: 100px;
    overflow-y: auto;
  }}
  .node-label {{
    font-size: 10px;
    pointer-events: none;
    font-family: 'Calibri', sans-serif;
    fill: var(--ga-dark);
  }}
  .node-label.ref {{
    font-weight: 700;
    fill: var(--ga-orange);
    font-size: 11px;
  }}
  .node-label.id-line {{
    font-weight: 600;
    font-size: 9.5px;
    fill: var(--ga-dark);
  }}
  .node-label.short-line {{
    font-style: italic;
    font-size: 8.5px;
    fill: #777;
  }}
  /* T3 Enabling cloud */
  .enabling-cloud {{
    fill: var(--t3);
    fill-opacity: 0.06;
    stroke: var(--t3);
    stroke-opacity: 0.25;
    stroke-width: 1.2;
    stroke-dasharray: 4 4;
    pointer-events: none;
    filter: url(#cloud-blur);
  }}
  .enabling-cloud-label {{
    fill: var(--t3);
    fill-opacity: 0.55;
    font-size: 11px;
    font-style: italic;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    pointer-events: none;
  }}
  /* TOC region backgrounds (3 bands per GA Results Framework) */
  .region {{ pointer-events: none; }}
  .region-impact    {{ fill: var(--ga-orange); fill-opacity: 0.035;
                       stroke: var(--ga-orange); stroke-opacity: 0.22;
                       stroke-width: 1; stroke-dasharray: 6 4; }}
  .region-policy    {{ fill: var(--ga-green);  fill-opacity: 0.045;
                       stroke: var(--ga-green); stroke-opacity: 0.22;
                       stroke-width: 1; stroke-dasharray: 6 4; }}
  .region-financing {{ fill: var(--ga-blue);   fill-opacity: 0.045;
                       stroke: var(--ga-blue);  stroke-opacity: 0.22;
                       stroke-width: 1; stroke-dasharray: 6 4; }}
  .region-label {{
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.16em;
    pointer-events: none;
    fill-opacity: 0.55;
  }}
  .region-label-impact    {{ fill: var(--ga-orange); }}
  .region-label-policy    {{ fill: var(--ga-green);  }}
  .region-label-financing {{ fill: var(--ga-blue);   }}
  .subcluster-label {{
    font-size: 9px;
    font-style: italic;
    fill: var(--ga-dark);
    fill-opacity: 0.45;
    pointer-events: none;
    text-anchor: middle;
    letter-spacing: 0.04em;
  }}
  .causal-arrow {{
    stroke: var(--ga-dark);
    stroke-opacity: 0.28;
    stroke-width: 1.6;
    stroke-dasharray: 5 4;
    marker-end: url(#arrow-head);
    pointer-events: none;
    fill: none;
  }}
  .causal-arrow-label {{
    font-size: 9px;
    font-style: italic;
    fill: var(--ga-dark);
    fill-opacity: 0.5;
    pointer-events: none;
    text-anchor: middle;
  }}
  .link {{
    stroke-opacity: 0.5;
    transition: stroke-opacity 0.2s;
  }}
  .link.anchor-to-ref      {{ stroke: var(--t1);  stroke-width: 2.4; }}
  .link.contributor-to-anchor {{ stroke: var(--t2); stroke-width: 1.4; stroke-dasharray: 3 3; }}
  .link.dim {{ stroke-opacity: 0.08; }}
  .node {{
    cursor: pointer;
    transition: opacity 0.2s;
  }}
  .node.dim {{ opacity: 0.18; }}
  .node-circle {{
    stroke: #fff;
    stroke-width: 2;
  }}
  .node.selected .node-circle {{
    stroke: var(--ga-orange);
    stroke-width: 4;
  }}
  .footer {{
    grid-column: 1 / -1;
    padding: 8px 28px;
    background: var(--ga-gray);
    border-top: 1px solid var(--ga-gray-2);
    font-size: 10px;
    color: #666;
    text-align: center;
  }}
</style>
</head>
<body>
<header>
  <h1><b>Global Accelerator</b> · Theory of Change — Indicator network</h1>
  <div class="sub">{country}</div>
  <div class="meta">{n_total} indicators · {n_anchors} anchors · {n_contributors} contributors · {n_enabling} enabling · generated {date_str}</div>
</header>
<main>
  <div id="canvas-wrap">
    <svg id="canvas"></svg>
  </div>
  <aside>
    <div class="stats">
      <div><span class="num">{n_total}</span> indicators</div>
      <div><span class="num">{n_refs_used}</span> GA Reference areas covered</div>
      <div><span class="num">{n_anchors}</span> Tier 1 anchors (drive the goals)</div>
      <div><span class="num">{n_contributors}</span> Tier 2 contributors (supporting)</div>
      <div><span class="num">{n_enabling}</span> Tier 3 enabling (capacity)</div>
    </div>

    <h3>Legend (click to filter)</h3>
    <div class="legend-row" data-tier="REF"><span class="swatch ref"></span> GA Reference indicator <span class="legend-count" id="cnt-ref"></span></div>
    <div class="legend-row" data-tier="Tier 1 Anchor"><span class="swatch t1"></span> Tier 1 Anchor <span class="legend-count" id="cnt-t1"></span></div>
    <div class="legend-row" data-tier="Tier 2 Contributor"><span class="swatch t2"></span> Tier 2 Contributor <span class="legend-count" id="cnt-t2"></span></div>
    <div class="legend-row" data-tier="Tier 3 Enabling"><span class="swatch t3"></span> Tier 3 Enabling <span class="legend-count" id="cnt-t3"></span></div>
    <div class="legend-row" data-tier="Tier 0 Unclassified"><span class="swatch t0"></span> Tier 0 Unclassified <span class="legend-count" id="cnt-t0"></span></div>

    <h3>Filter by GA Reference</h3>
    <select id="ref-filter">
      <option value="__all__">— All GA Reference areas —</option>
    </select>

    <h3>Selected indicator</h3>
    <div id="details">
      <div class="placeholder">Click any node to see details</div>
    </div>

    <h3>How to read this</h3>
    <div style="font-size: 11px; line-height: 1.5; color: #555;">
      <p>Each <b>orange square</b> is a GA Results Framework reference indicator.</p>
      <p><b>Green circles</b> (Tier 1 Anchors) connect to a REF via a solid green line — they are the country's headline indicators.</p>
      <p><b>Amber circles</b> (Tier 2 Contributors) connect to an anchor via a dashed line — they provide supporting evidence.</p>
      <p><b>Purple circles</b> (Tier 3 Enabling) float separately — they measure institutional capacity, not outcomes.</p>
      <p><b>Proximity</b> indicates TOC relationship strength: anchors gravitate towards their REF; contributors towards their anchor.</p>
    </div>
  </aside>
</main>
<div class="footer">
  Source: GA Indicators Database (Notion) · GA Results Framework · ILO Global Accelerator
</div>

<script>
const DATA = {data_json};

const TIER_COLOR = {{
  "REF":                 "var(--ref)",
  "Tier 1 Anchor":       "var(--t1)",
  "Tier 2 Contributor":  "var(--t2)",
  "Tier 3 Enabling":     "var(--t3)",
  "Tier 0 Unclassified": "var(--t0)",
  "Unclassified":        "var(--t0)",
}};
const TIER_RADIUS = {{
  "REF": 22,
  "Tier 1 Anchor": 13,
  "Tier 2 Contributor": 9,
  "Tier 3 Enabling": 9,
  "Tier 0 Unclassified": 9,
  "Unclassified": 9,
}};

// Count nodes per tier for legend
const counts = {{ "REF": 0, "Tier 1 Anchor": 0, "Tier 2 Contributor": 0, "Tier 3 Enabling": 0, "Tier 0 Unclassified": 0 }};
DATA.nodes.forEach(n => {{ if (counts[n.type] !== undefined) counts[n.type] += 1; }});
document.getElementById("cnt-ref").textContent = counts["REF"];
document.getElementById("cnt-t1").textContent  = counts["Tier 1 Anchor"];
document.getElementById("cnt-t2").textContent  = counts["Tier 2 Contributor"];
document.getElementById("cnt-t3").textContent  = counts["Tier 3 Enabling"];
document.getElementById("cnt-t0").textContent  = counts["Tier 0 Unclassified"];

// Populate REF filter
const refSelect = document.getElementById("ref-filter");
DATA.stats.refs_used.forEach(ref => {{
  const opt = document.createElement("option");
  opt.value = ref;
  opt.textContent = ref;
  refSelect.appendChild(opt);
}});

// Build adjacency for the contributor → anchor → REF lookup
const linksByNode = {{}};
DATA.links.forEach(l => {{
  const s = typeof l.source === "string" ? l.source : l.source.id;
  const t = typeof l.target === "string" ? l.target : l.target.id;
  (linksByNode[s] = linksByNode[s] || []).push({{ neighbor: t, kind: l.kind }});
  (linksByNode[t] = linksByNode[t] || []).push({{ neighbor: s, kind: l.kind }});
}});

// Pre-compute which REF each indicator belongs to (for filter)
const nodeRef = {{}};
DATA.nodes.forEach(n => {{
  if (n.type === "REF") nodeRef[n.id] = n.id;
  else if (n.type === "Tier 1 Anchor" && n.ref) nodeRef[n.id] = n.ref;
}});
// Contributors → their anchor's REF
DATA.nodes.forEach(n => {{
  if (n.type === "Tier 2 Contributor") {{
    const neighbors = linksByNode[n.id] || [];
    for (const nb of neighbors) {{
      const anchorRef = nodeRef[nb.neighbor];
      if (anchorRef) {{ nodeRef[n.id] = anchorRef; break; }}
    }}
  }}
}});

// SVG setup
const svg = d3.select("#canvas");
const wrap = document.getElementById("canvas-wrap");
let W = wrap.clientWidth, H = wrap.clientHeight;
svg.attr("viewBox", [0, 0, W, H]);

// Defs: blur filter for the enabling cloud + arrowhead for causal arrows
const defs = svg.append("defs");
defs.append("filter")
  .attr("id", "cloud-blur")
  .attr("x", "-20%").attr("y", "-20%")
  .attr("width", "140%").attr("height", "140%")
  .append("feGaussianBlur")
  .attr("in", "SourceGraphic")
  .attr("stdDeviation", "2");
defs.append("marker")
  .attr("id", "arrow-head")
  .attr("viewBox", "0 -5 10 10")
  .attr("refX", 8).attr("refY", 0)
  .attr("markerWidth", 7).attr("markerHeight", 7)
  .attr("orient", "auto")
  .append("path")
  .attr("d", "M0,-4L8,0L0,4")
  .attr("fill", "var(--ga-dark)")
  .attr("fill-opacity", 0.5);

const g = svg.append("g");

// Region backgrounds — drawn FIRST (deepest layer)
const regionsLayer = g.append("g").attr("class", "regions-layer");
const arrowsLayer  = g.append("g").attr("class", "arrows-layer");

// Region coordinates (relative 0..1 → multiplied by W/H at draw time)
const REGIONS = [
  {{id:"impact",    x:0.02, y:0.05, w:0.96, h:0.45, label:"IMPACT ON PEOPLE & ENTERPRISES"}},
  {{id:"policy",    x:0.04, y:0.58, w:0.42, h:0.36, label:"POLICY / INSTITUTIONAL CHANGES"}},
  {{id:"financing", x:0.54, y:0.58, w:0.42, h:0.36, label:"IMPROVED FINANCING"}},
];

// Sub-cluster labels inside IMPACT
const SUBCLUSTERS = [
  {{x:0.18, y:0.49, label:"Jobs & enterprises"}},
  {{x:0.50, y:0.49, label:"Skills"}},
  {{x:0.78, y:0.49, label:"Social protection"}},
];

function drawRegions() {{
  regionsLayer.selectAll("*").remove();
  REGIONS.forEach(r => {{
    regionsLayer.append("rect")
      .attr("class", "region region-" + r.id)
      .attr("x", r.x * W).attr("y", r.y * H)
      .attr("width", r.w * W).attr("height", r.h * H)
      .attr("rx", 14).attr("ry", 14);
    regionsLayer.append("text")
      .attr("class", "region-label region-label-" + r.id)
      .attr("x", r.x * W + 14)
      .attr("y", r.y * H + 18)
      .text(r.label);
  }});
  SUBCLUSTERS.forEach(s => {{
    regionsLayer.append("text")
      .attr("class", "subcluster-label")
      .attr("x", s.x * W)
      .attr("y", s.y * H)
      .text(s.label);
  }});
}}

function drawArrows() {{
  arrowsLayer.selectAll("*").remove();
  // Two upward causal arrows: POLICY → IMPACT, FINANCING → IMPACT
  const arrows = [
    {{x: 0.25, y1: 0.58, y2: 0.52, label: "enables"}},
    {{x: 0.75, y1: 0.58, y2: 0.52, label: "enables"}},
  ];
  arrows.forEach(a => {{
    arrowsLayer.append("line")
      .attr("class", "causal-arrow")
      .attr("x1", a.x * W).attr("y1", a.y1 * H)
      .attr("x2", a.x * W).attr("y2", a.y2 * H);
    arrowsLayer.append("text")
      .attr("class", "causal-arrow-label")
      .attr("x", a.x * W + 6)
      .attr("y", (a.y1 + a.y2) / 2 * H + 3)
      .attr("text-anchor", "start")
      .text(a.label);
  }});
}}

drawRegions();
drawArrows();

// Cloud layer — atmospheric T3 envelope (between regions and links)
const cloudLayer = g.append("g").attr("class", "cloud-layer");
const cloudPath = cloudLayer.append("path")
  .attr("class", "enabling-cloud")
  .attr("d", "");
const cloudLabel = cloudLayer.append("text")
  .attr("class", "enabling-cloud-label")
  .attr("text-anchor", "middle")
  .text("");

// Zoom
svg.call(d3.zoom().scaleExtent([0.3, 4]).on("zoom", (e) => {{
  g.attr("transform", e.transform);
}}));

// Pin REF nodes to their canonical TOC layout positions
DATA.nodes.forEach(n => {{
  if (n.type === "REF" && n.layout_x !== undefined && n.layout_y !== undefined) {{
    n.fx = n.layout_x * W;
    n.fy = n.layout_y * H;
  }}
}});

// Lookup of REF id → normalised (x,y) for the anchor-pull force
const REF_POS = {{}};
DATA.nodes.filter(n => n.type === "REF").forEach(n => {{
  REF_POS[n.id] = [n.layout_x, n.layout_y];
}});

// Force simulation
// REFs are pinned (fx/fy set above) — anchors gravitate to them via link force.
// T1 anchors and T2 contributors flow via simulation.
// T3 enabling spread radially around the center (forms the atmospheric cloud).
// T0 unclassified pinned to bottom-right corner.
const simulation = d3.forceSimulation(DATA.nodes)
  .force("link", d3.forceLink(DATA.links)
    .id(d => d.id)
    .distance(l => l.kind === "anchor-to-ref" ? 70 : 40)
    .strength(l => l.kind === "anchor-to-ref" ? 0.7 : 0.9))
  .force("charge", d3.forceManyBody().strength(d => {{
    if (d.type === "REF") return 0;
    if (d.type === "Tier 1 Anchor") return -150;
    if (d.type === "Tier 3 Enabling") return -60;
    return -90;
  }}))
  .force("collide", d3.forceCollide(d => TIER_RADIUS[d.type] + 4))
  .force("radial-t3", d3.forceRadial(
    d => d.type === "Tier 3 Enabling" ? Math.min(W, H) * 0.46 : 0,
    W / 2, H / 2
  ).strength(d => d.type === "Tier 3 Enabling" ? 0.10 : 0))
  .force("x-t0", d3.forceX(W * 0.95).strength(d => d.type === "Tier 0 Unclassified" ? 0.20 : 0))
  .force("y-t0", d3.forceY(H * 0.95).strength(d => d.type === "Tier 0 Unclassified" ? 0.20 : 0))
  .force("x-anchor", d3.forceX(d => {{
    if (d.type !== "Tier 1 Anchor" || !d.ref) return W / 2;
    return (REF_POS[d.ref] || [0.5, 0.5])[0] * W;
  }}).strength(d => d.type === "Tier 1 Anchor" ? 0.06 : 0))
  .force("y-anchor", d3.forceY(d => {{
    if (d.type !== "Tier 1 Anchor" || !d.ref) return H / 2;
    return (REF_POS[d.ref] || [0.5, 0.5])[1] * H + 30;
  }}).strength(d => d.type === "Tier 1 Anchor" ? 0.06 : 0));

// Links
const link = g.append("g").attr("class", "links")
  .selectAll("line").data(DATA.links).join("line")
  .attr("class", d => "link " + d.kind);

// Nodes
const node = g.append("g").attr("class", "nodes")
  .selectAll("g").data(DATA.nodes).join("g")
  .attr("class", "node")
  .call(d3.drag()
    .on("start", (event, d) => {{
      if (!event.active) simulation.alphaTarget(0.3).restart();
      d.fx = d.x; d.fy = d.y;
    }})
    .on("drag", (event, d) => {{ d.fx = event.x; d.fy = event.y; }})
    .on("end", (event, d) => {{
      if (!event.active) simulation.alphaTarget(0);
      d.fx = null; d.fy = null;
    }}));

// Shape: REFs are squares, indicators are circles
node.each(function(d) {{
  const sel = d3.select(this);
  if (d.type === "REF") {{
    sel.append("rect")
      .attr("class", "node-circle")
      .attr("width", TIER_RADIUS[d.type] * 2)
      .attr("height", TIER_RADIUS[d.type] * 2)
      .attr("x", -TIER_RADIUS[d.type])
      .attr("y", -TIER_RADIUS[d.type])
      .attr("rx", 4)
      .attr("fill", TIER_COLOR[d.type]);
  }} else {{
    sel.append("circle")
      .attr("class", "node-circle")
      .attr("r", TIER_RADIUS[d.type] || 9)
      .attr("fill", TIER_COLOR[d.type] || "var(--t0)");
  }}
}});

// Labels — two lines for indicators: ID (bold) + short keyword (italic, lighter)
node.each(function(d) {{
  const sel = d3.select(this);
  if (d.type === "REF") {{
    sel.append("text")
      .attr("class", "node-label ref")
      .attr("y", TIER_RADIUS[d.type] + 14)
      .attr("text-anchor", "middle")
      .text(d.label);
  }} else {{
    const id = d.indID || d.id;
    // ID line
    sel.append("text")
      .attr("class", "node-label id-line")
      .attr("y", TIER_RADIUS[d.type] + 11)
      .attr("text-anchor", "middle")
      .text(id);
    // Short keyword line (only if present and meaningful)
    if (d.short && d.short.length > 0) {{
      sel.append("text")
        .attr("class", "node-label short-line")
        .attr("y", TIER_RADIUS[d.type] + 22)
        .attr("text-anchor", "middle")
        .text(d.short);
    }}
  }}
}});

// Tooltip on hover
node.append("title").text(d => {{
  if (d.type === "REF") return `${{d.id}}\n${{d.label}}`;
  const parts = [d.indID, d.name];
  if (d.baseline !== null && d.baseline !== undefined) parts.push(`Baseline: ${{d.baseline}}`);
  if (d.target !== null && d.target !== undefined)     parts.push(`Target: ${{d.target}}`);
  if (d.current !== null && d.current !== undefined)   parts.push(`Current: ${{d.current}}`);
  return parts.join("\n");
}});

// Click → details
let selectedId = null;
node.on("click", (event, d) => {{
  selectedId = d.id;
  node.classed("selected", n => n.id === d.id);
  renderDetails(d);
  highlightNeighbors(d.id);
  event.stopPropagation();
}});
svg.on("click", () => {{
  selectedId = null;
  node.classed("selected", false);
  document.getElementById("details").innerHTML = '<div class="placeholder">Click any node to see details</div>';
  document.getElementById("details").classList.remove("active");
  node.classed("dim", false);
  link.classed("dim", false);
}});

function renderDetails(d) {{
  const det = document.getElementById("details");
  det.classList.add("active");
  if (d.type === "REF") {{
    det.innerHTML = `
      <div class="label">GA Reference Indicator</div>
      <div class="ind-name">${{d.label}}</div>
      <span class="ind-id">${{d.id}}</span>
      <div class="label" style="margin-top:10px">Part of</div>
      <div>GA Results Framework</div>`;
    return;
  }}
  const fmtv = v => (v === null || v === undefined) ? "—" : (Math.abs(v) >= 1000 ? (v/1000).toFixed(1)+"K" : v.toLocaleString());
  det.innerHTML = `
    <div class="label">${{d.type}}</div>
    <div class="ind-name">${{d.name || "(no name)"}}</div>
    <span class="ind-id">${{d.indID}}</span>
    <div class="label" style="margin-top:10px">Category / Level / Unit</div>
    <div>${{d.category || "—"}} · ${{d.level || "—"}} · ${{d.unit || "—"}}</div>
    <div class="values">
      <div><div class="v-num">${{fmtv(d.baseline)}}</div><div class="v-lbl">Baseline</div></div>
      <div><div class="v-num">${{fmtv(d.target)}}</div><div class="v-lbl">Target</div></div>
      <div><div class="v-num">${{fmtv(d.current)}}</div><div class="v-lbl">Current</div></div>
    </div>
    ${{d.ref ? `<div class="label" style="margin-top:10px">Links to GA REF</div><div><b>${{d.ref}}</b></div>` : ""}}
    ${{d.notes ? `<div class="label" style="margin-top:10px">Validation notes</div><div class="notes">${{d.notes}}</div>` : ""}}
  `;
}}

function highlightNeighbors(id) {{
  const neighbors = new Set([id]);
  (linksByNode[id] || []).forEach(nb => neighbors.add(nb.neighbor));
  // Two-hop for REF (show contributors too)
  Array.from(neighbors).forEach(n => {{
    (linksByNode[n] || []).forEach(nb => neighbors.add(nb.neighbor));
  }});
  node.classed("dim", n => !neighbors.has(n.id));
  link.classed("dim", l => {{
    const s = typeof l.source === "object" ? l.source.id : l.source;
    const t = typeof l.target === "object" ? l.target.id : l.target;
    return !(neighbors.has(s) && neighbors.has(t));
  }});
}}

// Legend filter
const tierFilter = new Set();  // hidden tiers
document.querySelectorAll(".legend-row").forEach(row => {{
  row.addEventListener("click", () => {{
    const tier = row.dataset.tier;
    if (tierFilter.has(tier)) {{ tierFilter.delete(tier); row.classList.remove("muted"); }}
    else                       {{ tierFilter.add(tier);     row.classList.add("muted"); }}
    applyFilters();
  }});
}});

// REF filter
refSelect.addEventListener("change", applyFilters);

function applyFilters() {{
  const selectedRef = refSelect.value;
  node.style("display", n => {{
    if (tierFilter.has(n.type)) return "none";
    if (selectedRef !== "__all__" && nodeRef[n.id] !== selectedRef) return "none";
    return null;
  }});
  link.style("display", l => {{
    const s = typeof l.source === "object" ? l.source.id : l.source;
    const t = typeof l.target === "object" ? l.target.id : l.target;
    const sn = DATA.nodes.find(x => x.id === s);
    const tn = DATA.nodes.find(x => x.id === t);
    if (!sn || !tn) return "none";
    if (tierFilter.has(sn.type) || tierFilter.has(tn.type)) return "none";
    if (selectedRef !== "__all__" &&
        (nodeRef[s] !== selectedRef || nodeRef[t] !== selectedRef)) return "none";
    return null;
  }});
}}

// Identify T3 nodes for the cloud
const t3Nodes = DATA.nodes.filter(n => n.type === "Tier 3 Enabling");
const cloudVisible = t3Nodes.length > 0;
if (!cloudVisible) {{
  cloudPath.style("display", "none");
  cloudLabel.style("display", "none");
}}

// Cardinal-closed curve generator for the smoothed cloud outline
const cloudCurve = d3.line().curve(d3.curveCatmullRomClosed.alpha(0.8));

function updateCloud() {{
  if (!cloudVisible) return;
  const pts = t3Nodes
    .filter(n => n.x !== undefined && n.y !== undefined)
    .map(n => [n.x, n.y]);
  if (pts.length === 0) return;

  let outline;
  if (pts.length === 1) {{
    // Single node — draw a soft circle of "halo" points around it
    const [cx, cy] = pts[0];
    const r = 55;
    outline = d3.range(10).map(i => {{
      const a = (i / 10) * 2 * Math.PI;
      // Slight randomization for organic feel (deterministic per index)
      const jitter = 1 + 0.18 * Math.sin(i * 1.7);
      return [cx + r * jitter * Math.cos(a), cy + r * jitter * Math.sin(a)];
    }});
  }} else if (pts.length === 2) {{
    // Two nodes — draw an elongated oval around them
    const [a, b] = pts;
    const cx = (a[0] + b[0]) / 2, cy = (a[1] + b[1]) / 2;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const angle = Math.atan2(dy, dx);
    const len = Math.sqrt(dx*dx + dy*dy) / 2 + 50;
    const wid = 50;
    outline = d3.range(12).map(i => {{
      const t = (i / 12) * 2 * Math.PI;
      const lx = len * Math.cos(t);
      const ly = wid * Math.sin(t);
      return [cx + lx * Math.cos(angle) - ly * Math.sin(angle),
              cy + lx * Math.sin(angle) + ly * Math.cos(angle)];
    }});
  }} else {{
    // 3+ nodes — convex hull + outward padding
    const hull = d3.polygonHull(pts);
    if (!hull) return;
    const cx = d3.mean(hull, p => p[0]);
    const cy = d3.mean(hull, p => p[1]);
    const padding = 45;
    // Expand each hull point outward + add intermediate points for smoothness
    outline = [];
    for (let i = 0; i < hull.length; i++) {{
      const p = hull[i];
      const next = hull[(i + 1) % hull.length];
      const v = [p[0] - cx, p[1] - cy];
      const m = Math.hypot(v[0], v[1]);
      outline.push([p[0] + (v[0]/m) * padding, p[1] + (v[1]/m) * padding]);
      // Midpoint with outward bulge for cloud bumps
      const mid = [(p[0] + next[0]) / 2, (p[1] + next[1]) / 2];
      const vm = [mid[0] - cx, mid[1] - cy];
      const mm = Math.hypot(vm[0], vm[1]);
      outline.push([mid[0] + (vm[0]/mm) * (padding + 12), mid[1] + (vm[1]/mm) * (padding + 12)]);
    }}
  }}

  cloudPath.attr("d", cloudCurve(outline));

  // Centroid for label placement (top of cloud)
  const cx = d3.mean(outline, p => p[0]);
  const minY = d3.min(outline, p => p[1]);
  cloudLabel
    .attr("x", cx)
    .attr("y", minY + 14)
    .text("Enabling capacity layer");
}}

// Tick
simulation.on("tick", () => {{
  link
    .attr("x1", d => d.source.x).attr("y1", d => d.source.y)
    .attr("x2", d => d.target.x).attr("y2", d => d.target.y);
  node.attr("transform", d => `translate(${{d.x}},${{d.y}})`);
  updateCloud();
}});

// Resize
window.addEventListener("resize", () => {{
  W = wrap.clientWidth; H = wrap.clientHeight;
  svg.attr("viewBox", [0, 0, W, H]);
  // Re-pin REF positions and redraw regions/arrows
  DATA.nodes.forEach(n => {{
    if (n.type === "REF" && n.layout_x !== undefined) {{
      n.fx = n.layout_x * W;
      n.fy = n.layout_y * H;
    }}
  }});
  drawRegions();
  drawArrows();
  simulation.alpha(0.5).restart();
}});
</script>
</body>
</html>
"""


def generate_html(graph, output_path):
    """Renders the HTML for one country."""
    s = graph["stats"]
    html = HTML_TEMPLATE.format(
        country=s["country"],
        n_total=s["n_total"],
        n_anchors=s["n_anchors"],
        n_contributors=s["n_contributors"],
        n_enabling=s["n_enabling"],
        n_refs_used=len(s["refs_used"]),
        date_str=date.today().isoformat(),
        data_json=json.dumps({
            "nodes": graph["nodes"],
            "links": graph["links"],
            "stats": graph["stats"],
        }, ensure_ascii=False),
    )
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)


def safe_filename(country):
    return re.sub(r"[^a-zA-Z0-9]+", "_", country).strip("_")


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    p = argparse.ArgumentParser(description="GA TOC interactive diagram generator")
    p.add_argument("csv", help="Path to the CSV exported from Notion")
    p.add_argument("--country", default=None, help="Single country to generate (default: all)")
    p.add_argument("--all", action="store_true", help="Generate one HTML per country")
    p.add_argument("--out", default="/mnt/user-data/outputs",
                   help="Output directory (default: /mnt/user-data/outputs)")
    args = p.parse_args()

    if not Path(args.csv).exists():
        print(f"ERROR: CSV not found: {args.csv}", file=sys.stderr)
        sys.exit(1)

    Path(args.out).mkdir(parents=True, exist_ok=True)

    # List countries present in CSV
    countries = set()
    with open(args.csv, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            rt = (row.get("Record Type") or "").strip()
            if rt not in ("Candidate", "Official"): continue
            c = clean_country(row.get("Country", ""))
            if not c:
                c = infer_country_from_id((row.get("Indicator ID") or "").strip())
            if c:
                countries.add(c)

    targets = []
    if args.country:
        targets = [args.country]
    elif args.all:
        targets = sorted(countries)
    else:
        print("ERROR: pass --country <name> or --all", file=sys.stderr)
        print(f"Available countries:", file=sys.stderr)
        for c in sorted(countries): print(f"  - {c}", file=sys.stderr)
        sys.exit(1)

    for country in targets:
        indicators = load_country(args.csv, country)
        if not indicators:
            print(f"⚠  Skipping {country}: no indicators found")
            continue
        graph = build_graph(indicators, country)
        out_path = os.path.join(args.out, f"GA_TOC_{safe_filename(country)}.html")
        generate_html(graph, out_path)
        print(f"\u2713 {country}: {graph['stats']['n_total']:>4} indicators "
              f"({graph['stats']['n_anchors']} anchors, "
              f"{graph['stats']['n_contributors']} contributors, "
              f"{graph['stats']['n_enabling']} enabling) → {out_path}")


if __name__ == "__main__":
    main()
