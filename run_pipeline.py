"""
run_pipeline.py — End-to-end pipeline runner for knowledge_spillover.

Chains together:
    1. Fetch CERN's own publications over a multi-year window (OpenAlex)
    2. For the most-cited of those, fetch who cites them afterward
       (forward citations = the knowledge-spillover graph)
    3. Fold in CERN's disclosed 2025 Knowledge Transfer highlights
    4. Save the graph to JSON and print headline spillover metrics
    5. Render an interactive HTML visualisation combining both layers

Usage:
    python run_pipeline.py                                  # defaults (CERN, 2016-2025)
    python run_pipeline.py --year-start 2010 --year-end 2025
    python run_pipeline.py --seeds 20 --max-citing 100      # larger, slower crawl
    python run_pipeline.py --skip-fetch                      # reuse existing citation_graph.json
    python run_pipeline.py --no-kt                           # skip the KT-highlights panel
    python run_pipeline.py --no-cache                        # bypass the on-disk response cache
    python run_pipeline.py --clear-cache                     # wipe cached responses, then run fresh

All intermediate and output files are written to the working directory.

Requirements:
    pip install -r requirements.txt

Requires an OpenAlex API key (free): https://openalex.org/api-key
    cp .env.example .env   # then edit .env and set OPENALEX_API_KEY
"""

import argparse
import json
import sys
from pathlib import Path

# ── Resolve sibling modules whether run from repo root or elsewhere ──
sys.path.insert(0, str(Path(__file__).parent))

import ingestion
from ingestion import (
    get_cern_works,
    build_spillover_graph,
    compute_spillover_metrics,
    fetch_cern_kt_highlights,
    require_api_key,
    clear_cache,
)
from visualisation import visualise_graph, load_graph_from_json


# ─────────────────────────────────────────────────────────────────
# Defaults
# ─────────────────────────────────────────────────────────────────

DEFAULT_ROR        = ingestion.CERN_ROR
DEFAULT_YEAR_START = 2016
DEFAULT_YEAR_END   = 2025
DEFAULT_SEEDS      = 15     # how many top-cited CERN works to use as seeds
DEFAULT_MAX_CITING = 50     # max citing works to pull per seed
GRAPH_JSON         = "citation_graph.json"
GRAPH_HTML         = "citation_graph.html"


# ─────────────────────────────────────────────────────────────────
# Pipeline steps
# ─────────────────────────────────────────────────────────────────

def step_fetch_seeds(
    ror: str, year_start: int, year_end: int, n_seeds: int, use_cache: bool = True
) -> list[dict]:
    """
    Step 1 — Fetch CERN's most-cited works over [year_start, year_end].

    A wide year range matters here: forward citations need time to
    accumulate, so very recent papers won't have any yet. Sorting by
    citation count and taking the top N biases toward papers most
    likely to have a rich set of later citers to explore.
    """
    print(f"\n[1/4] Fetching {year_start}-{year_end} works for ROR {ror} …")
    works = get_cern_works(
        ror, year_start=year_start, year_end=year_end,
        max_results=max(n_seeds * 3, 30), use_cache=use_cache,
    )

    if not works:
        print("  ⚠  No works returned. Check ROR ID, year range, and API key.")
        sys.exit(1)

    seed_works = works[:n_seeds]   # already sorted by cited_by_count desc
    print(f"  Found {len(works)} works total. Using top {len(seed_works)} as seeds:")
    for w in seed_works:
        cit = w.get("cited_by_count", 0)
        title = (w.get("title") or "Untitled")[:65]
        print(f"    cit={cit:>5}  {title}")

    return seed_works


def step_build_graph(seed_works: list[dict], max_citing: int, use_cache: bool = True) -> dict:
    """
    Step 2 — Build the forward-citation spillover graph from the seeds.

    Saves the result to GRAPH_JSON for reuse and inspection.
    """
    print(f"\n[2/4] Building spillover graph (max {max_citing} citing works per seed) …")
    print(f"  This will make roughly {len(seed_works)} x (a few paginated calls) API requests — please wait.")

    graph = build_spillover_graph(
        seed_works=seed_works,
        max_citing_per_work=max_citing,
        use_cache=use_cache,
    )

    with open(GRAPH_JSON, "w", encoding="utf-8") as f:
        json.dump(graph, f, indent=2)

    n_nodes = len(graph["nodes"])
    n_edges = len(graph["edges"])
    print(f"  Graph built: {n_nodes} nodes, {n_edges} edges  →  saved to {GRAPH_JSON}")
    return graph


def step_metrics(graph: dict) -> dict:
    """Step 3 — Compute and print headline spillover metrics."""
    print(f"\n[3/4] Computing spillover metrics …")
    metrics = compute_spillover_metrics(graph)
    print(f"  Citing works found       : {metrics['total_citing_works']}")
    print(f"  Cross-domain share       : {metrics['cross_domain_share']:.0%}")
    print(f"  Cited by ≥1 company share: {metrics['company_cited_share']:.0%}")
    print(f"  By domain: {metrics['by_domain']}")
    print(f"  Top citing countries: {metrics['by_country']}")
    return metrics


def step_visualise(graph: dict, metrics: dict | None, include_kt: bool) -> str:
    """Step 4 — Fold in KT highlights (optional) and render the HTML."""
    print(f"\n[4/4] Rendering visualisation …")
    kt_summary = None
    if include_kt:
        try:
            kt = fetch_cern_kt_highlights()
            kt_summary = kt["summary"]
            if kt.get("posts_error"):
                print(f"  ⚠  Could not fetch CERN KT posts/pages ({kt['posts_error']}); "
                      f"showing the disclosed-layer stats panel from transcribed figures only.")
        except Exception as e:
            print(f"  ⚠  Could not fetch CERN KT highlights ({e}); continuing without that panel.")

    path = visualise_graph(graph, output_path=GRAPH_HTML, kt_summary=kt_summary, metrics=metrics)
    return path


# ─────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="knowledge_spillover end-to-end pipeline: CERN forward-citation spillover graph"
    )
    parser.add_argument(
        "--ror", default=DEFAULT_ROR,
        help=f"ROR ID of the seed institution (default: CERN = {DEFAULT_ROR})",
    )
    parser.add_argument(
        "--year-start", type=int, default=DEFAULT_YEAR_START,
        help=f"First publication year to include (default: {DEFAULT_YEAR_START})",
    )
    parser.add_argument(
        "--year-end", type=int, default=DEFAULT_YEAR_END,
        help=f"Last publication year to include (default: {DEFAULT_YEAR_END})",
    )
    parser.add_argument(
        "--seeds", type=int, default=DEFAULT_SEEDS,
        help=f"Number of top-cited CERN works to use as seeds (default: {DEFAULT_SEEDS})",
    )
    parser.add_argument(
        "--max-citing", type=int, default=DEFAULT_MAX_CITING,
        help=f"Max citing works to fetch per seed (default: {DEFAULT_MAX_CITING})",
    )
    parser.add_argument(
        "--skip-fetch", action="store_true",
        help=f"Skip steps 1-2 and load existing {GRAPH_JSON} directly.",
    )
    parser.add_argument(
        "--no-kt", action="store_true",
        help="Skip fetching CERN KT highlights (network-independent, faster runs).",
    )
    parser.add_argument(
        "--output", default=GRAPH_HTML,
        help=f"Output HTML path (default: {GRAPH_HTML})",
    )
    parser.add_argument(
        "--no-cache", action="store_true",
        help="Bypass the on-disk OpenAlex response cache and always hit the network.",
    )
    parser.add_argument(
        "--clear-cache", action="store_true",
        help="Delete all cached OpenAlex responses before running (implies fresh data for this run).",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  knowledge_spillover pipeline")
    print("=" * 60)

    if args.clear_cache:
        n = clear_cache()
        print(f"\n--clear-cache: removed {n} cached response file(s).")

    use_cache = not args.no_cache

    if not args.skip_fetch:
        try:
            require_api_key()
        except RuntimeError as e:
            print(f"\n{e}")
            sys.exit(1)

    if args.skip_fetch:
        print(f"\n--skip-fetch: loading graph from {GRAPH_JSON} …")
        graph = load_graph_from_json(GRAPH_JSON)
    else:
        seed_works = step_fetch_seeds(args.ror, args.year_start, args.year_end, args.seeds, use_cache=use_cache)
        graph = step_build_graph(seed_works, args.max_citing, use_cache=use_cache)

    metrics = step_metrics(graph)
    output = step_visualise(graph, metrics, include_kt=not args.no_kt)

    print("\n" + "=" * 60)
    print(f"  Done!  Open {output} in your browser.")
    print("=" * 60)


if __name__ == "__main__":
    main()
