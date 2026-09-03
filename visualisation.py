"""
visualisation.py — Knowledge-spillover graph visualiser for knowledge_spillover.

Loads a spillover graph (from ingestion.build_spillover_graph or a saved JSON
file) and renders an interactive node-link diagram as a standalone HTML file
using Pyvis. An arrow A → B means "CERN work A was later cited by work B" —
i.e. knowledge flowing OUT of CERN, not a citation-list direction.

Requirements:
    pip install pyvis networkx

Usage (standalone):
    python visualisation.py                          # loads citation_graph.json
    python visualisation.py --input my_graph.json   # loads a specific file
    python visualisation.py --output graph.html      # custom output path

Usage (as a module):
    from ingestion import build_spillover_graph, get_cern_works, fetch_cern_kt_highlights
    from visualisation import visualise_graph

    works = get_cern_works(year_start=2016, year_end=2025, max_results=20)
    graph = build_spillover_graph(works[:10], max_citing_per_work=50)
    kt = fetch_cern_kt_highlights()
    visualise_graph(graph, output_path="citation_graph.html", kt_summary=kt["summary"])
"""

import json
import argparse
from pathlib import Path
from typing import Optional

# ─────────────────────────────────────────────────────────────────
# Colour palette
#
# Categorical hues below are the dataviz skill's validated default
# palette, slots 1/2/3 (blue/orange/aqua) — chosen specifically because
# that trio clears the CVD and contrast checks even under "all pairs
# visible at once" (the relevant case for a node-link diagram, where
# every category can appear side by side, unlike a bar chart where only
# adjacent bars matter). Validated against this exact background with:
#   node scripts/validate_palette.js "#3987e5,#d95926,#199e70" \
#       --mode dark --surface "#0f1117" --pairs all
# A 4th or 5th hue would fall outside the all-pairs-safe zone, so
# "institution type" (e.g. company vs. academic) is encoded separately
# via a border ring rather than a new colour — see NODE_BORDER below.
# ─────────────────────────────────────────────────────────────────

PALETTE = {
    "background":       "#0f1117",
    "node_cern":        "#3987e5",   # CERN seed paper (categorical slot 1)
    "node_spillover":   "#d95926",   # citing work OUTSIDE CERN's home domain (slot 2)
    "node_same_domain": "#199e70",   # citing work still inside Physical Sciences (slot 3)
    "edge":             "#2a3550",
    "edge_highlight":   "#3987e5",
    "font":             "#c3c2b7",
    "font_strong":      "#ffffff",
    "panel_bg":         "rgba(15,17,23,0.90)",
    "panel_border":     "#2a3550",
    "muted":            "#6a7a9a",
}

NODE_SIZE_MIN = 10
NODE_SIZE_MAX = 45
COMPANY_BORDER_COLOR = "#ffffff"   # secondary encoding: industry-cited ring
COMPANY_BORDER_WIDTH = 3


def _classify_node(attrs: dict, home_domain: str) -> str:
    """
    Assign one of three fixed categories, in a fixed order (never cycled):

    "cern"        — a seed CERN paper (the graph's anchor nodes)
    "spillover"   — a citing work outside CERN's home domain — the
                    headline category: this is cross-field diffusion
    "same_domain" — a citing work still inside Physical Sciences —
                    citation stayed "close to home"
    """
    if attrs.get("kind") == "cern":
        return "cern"
    domain = attrs.get("domain")
    if domain and domain == home_domain:
        return "same_domain"
    return "spillover"   # includes unknown/missing domain — conservative default


def _node_size(citation_count: int, max_citations: int) -> float:
    if max_citations == 0:
        return NODE_SIZE_MIN
    ratio = min(citation_count / max_citations, 1.0)
    return NODE_SIZE_MIN + ratio * (NODE_SIZE_MAX - NODE_SIZE_MIN)


def _short_label(title: str, max_len: int = 40) -> str:
    if not title:
        return "Untitled"
    return title if len(title) <= max_len else title[: max_len - 1] + "…"


def _tooltip(node_id: str, attrs: dict, category: str) -> str:
    title = attrs.get("title") or "Untitled"
    year = attrs.get("year") or "?"
    cit = attrs.get("citations", 0)
    domain = attrs.get("domain") or "Unknown domain"
    field = attrs.get("field")
    inst_types = ", ".join(attrs.get("institution_types", [])) or "?"
    countries = ", ".join(attrs.get("countries", [])) or "?"
    short_id = node_id.replace("https://openalex.org/", "")

    lines = [title, "", f"Year: {year}  |  Citations: {cit}"]
    if category == "cern":
        lines.append("CERN seed paper")
    else:
        label = "Cross-domain spillover" if category == "spillover" else "Same-domain citation"
        lines.append(label)
        lines.append(f"Domain: {domain}" + (f" ({field})" if field else ""))
        lines.append(f"Institution type(s): {inst_types}")
        lines.append(f"Country/ies: {countries}")
    lines.append(f"ID: {short_id}")
    return "\n".join(lines)


def visualise_graph(
    graph: dict,
    output_path: str = "citation_graph.html",
    kt_summary: Optional[dict] = None,
    metrics: Optional[dict] = None,
    notebook: bool = False,
) -> str:
    """
    Render the knowledge-spillover graph as an interactive HTML file.

    Parameters
    ----------
    graph : dict
        The graph dict from ingestion.build_spillover_graph, with keys
        "nodes" (dict), "edges" (list of [src, dst] pairs), and
        "home_domain" (str).
    output_path : str
        Where to write the HTML file.
    kt_summary : dict, optional
        The "summary" block from ingestion.fetch_cern_kt_highlights.
        When given, it's rendered as a second panel alongside the
        network — the "disclosed" layer of the spillover story next to
        the citation-inferred one.
    metrics : dict, optional
        The dict from ingestion.compute_spillover_metrics. When given,
        headline stats (cross-domain share, top domains) are shown too.
    notebook : bool
        Set True for Jupyter inline rendering.

    Returns
    -------
    str
        Absolute path to the generated HTML file.
    """
    try:
        from pyvis.network import Network
    except ImportError:
        raise ImportError(
            "Pyvis is required for visualisation.\n"
            "Install with:  pip install pyvis"
        )

    nodes = graph.get("nodes", {})
    edges = graph.get("edges", [])
    home_domain = graph.get("home_domain", "Physical Sciences")

    if not nodes:
        raise ValueError(
            "Graph has no nodes. Run ingestion.build_spillover_graph first."
        )

    # ── Classification & sizing ───────────────────────────────────
    classification = {nid: _classify_node(attrs, home_domain) for nid, attrs in nodes.items()}

    max_citations = max(
        (attrs.get("citations", 0) for attrs in nodes.values()), default=0
    )

    colour_map = {
        "cern":        PALETTE["node_cern"],
        "spillover":   PALETTE["node_spillover"],
        "same_domain": PALETTE["node_same_domain"],
    }

    # ── Build Pyvis network ───────────────────────────────────────
    net = Network(
        height="100vh",
        width="100%",
        bgcolor=PALETTE["background"],
        font_color=PALETTE["font"],
        directed=True,
        notebook=notebook,
        cdn_resources="in_line",
    )

    net.barnes_hut(
        gravity=-8000,
        central_gravity=0.3,
        spring_length=120,
        spring_strength=0.05,
        damping=0.09,
    )

    for node_id, attrs in nodes.items():
        cat = classification[node_id]
        colour = colour_map[cat]
        size = _node_size(attrs.get("citations", 0), max_citations)
        is_company = "company" in attrs.get("institution_types", [])

        # vis.js takes a plain hex string for a flat fill, or an object to
        # set border and background separately — used here for the
        # "cited by a company" ring, so it doesn't cost a 4th hue.
        colour_value = (
            {"background": colour, "border": COMPANY_BORDER_COLOR}
            if is_company
            else colour
        )

        net.add_node(
            node_id,
            label=_short_label(attrs.get("title", "")),
            title=_tooltip(node_id, attrs, cat),
            color=colour_value,
            size=size,
            font={"color": PALETTE["font"], "size": 11},
            borderWidth=COMPANY_BORDER_WIDTH if is_company else 0,
            borderWidthSelected=COMPANY_BORDER_WIDTH + 2,
            shadow=True,
        )

    for edge in edges:
        src, dst = edge[0], edge[1]
        if src in nodes and dst in nodes:
            net.add_edge(
                src,
                dst,
                color={
                    "color":     PALETTE["edge"],
                    "highlight": PALETTE["edge_highlight"],
                },
                width=1,
                arrows="to",
                smooth={"type": "curvedCW", "roundness": 0.1},
            )

    # ── Save, then inject legend + optional KT/metrics panel ────────
    # Not using net.save_graph()/write_html() here: pyvis opens the output
    # file with no explicit encoding, so it falls back to the platform's
    # default locale encoding — cp1252 on Windows, which can't represent
    # non-Latin-1 characters that show up in real paper titles (Greek
    # letters, math symbols, etc.) and raises UnicodeEncodeError. Render
    # the HTML ourselves and write it out as UTF-8 explicitly instead.
    output_path = str(Path(output_path).resolve())
    html = net.generate_html(notebook=notebook)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    n_cern = sum(1 for c in classification.values() if c == "cern")
    n_spillover = sum(1 for c in classification.values() if c == "spillover")
    n_same = sum(1 for c in classification.values() if c == "same_domain")

    legend_html = f"""
    <div id="ks-legend" style="
        position:fixed; top:18px; left:18px; z-index:999;
        background:{PALETTE['panel_bg']};
        border:1px solid {PALETTE['panel_border']}; border-radius:8px;
        padding:14px 18px;
        font-family:'Inter','Segoe UI',sans-serif;
        color:{PALETTE['font']}; font-size:13px; min-width:210px;">
      <div style="font-size:15px;font-weight:600;margin-bottom:10px;letter-spacing:.02em;color:{PALETTE['font_strong']};">
        CERN Knowledge Spillover
      </div>
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
        <span style="display:inline-block;width:12px;height:12px;border-radius:50%;
                     background:{PALETTE['node_cern']};"></span>
        <span>CERN seed paper ({n_cern})</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
        <span style="display:inline-block;width:12px;height:12px;border-radius:50%;
                     background:{PALETTE['node_spillover']};"></span>
        <span>Cross-domain spillover ({n_spillover})</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
        <span style="display:inline-block;width:12px;height:12px;border-radius:50%;
                     background:{PALETTE['node_same_domain']};"></span>
        <span>Same-domain citation ({n_same})</span>
      </div>
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
        <span style="display:inline-block;width:12px;height:12px;border-radius:50%;
                     background:{PALETTE['node_spillover']};border:2px solid {COMPANY_BORDER_COLOR};"></span>
        <span>White ring = cited by a company</span>
      </div>
      <div style="margin-top:10px;color:{PALETTE['muted']};font-size:11px;">
        Node size ∝ citation count<br>
        Arrow A → B: A (CERN) was later cited by B
      </div>
      <div style="margin-top:8px;color:{PALETTE['muted']};font-size:11px;">
        {len(nodes)} nodes · {len(edges)} edges
      </div>
    </div>
    """

    stats_html = ""
    if kt_summary or metrics:
        rows = []
        if metrics:
            rows.append(f"<div style='font-weight:600;color:{PALETTE['font_strong']};margin-bottom:4px;'>Citation-based spillover</div>")
            rows.append(f"<div>Cross-domain share: <b style='color:{PALETTE['font_strong']}'>{metrics.get('cross_domain_share', 0):.0%}</b></div>")
            rows.append(f"<div>Cited by ≥1 company: <b style='color:{PALETTE['font_strong']}'>{metrics.get('company_cited_share', 0):.0%}</b></div>")
            top_domains = list(metrics.get("by_domain", {}).items())[:4]
            if top_domains:
                rows.append("<div style='margin-top:6px;'>Top domains citing CERN:</div>")
                for d, n in top_domains:
                    rows.append(f"<div style='padding-left:8px;'>{d}: {n}</div>")
        if kt_summary:
            rows.append(f"<div style='font-weight:600;color:{PALETTE['font_strong']};margin-top:10px;margin-bottom:4px;'>CERN KT {kt_summary.get('year','')} (disclosed)</div>")
            rows.append(f"<div>Contracts signed: <b style='color:{PALETTE['font_strong']}'>{kt_summary.get('contracts_signed','?')}</b></div>")
            rows.append(f"<div>Deep-tech partners: <b style='color:{PALETTE['font_strong']}'>{kt_summary.get('deep_tech_partners','?')}</b> across {kt_summary.get('deep_tech_partner_countries','?')} countries</div>")
            rows.append(f"<div>CVC startups joined: <b style='color:{PALETTE['font_strong']}'>{kt_summary.get('cvc_startups_joined_2025','?')}</b></div>")

        stats_html = f"""
        <div id="ks-stats" style="
            position:fixed; top:18px; right:18px; z-index:999;
            background:{PALETTE['panel_bg']};
            border:1px solid {PALETTE['panel_border']}; border-radius:8px;
            padding:14px 18px;
            font-family:'Inter','Segoe UI',sans-serif;
            color:{PALETTE['font']}; font-size:13px; min-width:230px; max-width:280px;">
          {''.join(rows)}
        </div>
        """

    with open(output_path, "r", encoding="utf-8") as f:
        html = f.read()
    html = html.replace("</body>", legend_html + stats_html + "\n</body>")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"✓ Spillover graph saved → {output_path}")
    print(f"  {len(nodes)} nodes  ·  {len(edges)} edges")
    print(f"  CERN seeds: {n_cern}  ·  spillover: {n_spillover}  ·  same-domain: {n_same}")
    print("  Open in any browser to explore.")
    return output_path


def load_graph_from_json(json_path: str = "citation_graph.json") -> dict:
    """Load a graph dict previously saved by ingestion.build_spillover_graph."""
    path = Path(json_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Graph file not found: {json_path}\n"
            "Run ingestion.py (or run_pipeline.py) first to generate it."
        )
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ─────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Visualise a CERN knowledge-spillover citation graph."
    )
    parser.add_argument(
        "--input", "-i",
        default="citation_graph.json",
        help="Path to the graph JSON (default: citation_graph.json)",
    )
    parser.add_argument(
        "--output", "-o",
        default="citation_graph.html",
        help="Output HTML path (default: citation_graph.html)",
    )
    args = parser.parse_args()

    graph = load_graph_from_json(args.input)
    visualise_graph(graph, output_path=args.output)
