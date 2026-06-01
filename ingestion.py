"""
Access CERN 2025 Knowledge Transfer (KT) Highlights
and OpenAlex 2026 citation graph data.

Requirements:
    pip install requests pyalex

OpenAlex API key (free): https://openalex.org/api-key
  - Without key: 100 credits/day (testing only)
  - With free key: higher daily limits
"""

import requests
import json
import time
from typing import Optional

# ─────────────────────────────────────────────────────────────────
# SECTION 1 — CERN 2025 KT Highlights
# Source: https://kt-report-2025.web.cern.ch/
# The report is a public WordPress site; we scrape its REST API
# and/or key JSON-LD data. No authentication required.
# ─────────────────────────────────────────────────────────────────

CERN_KT_BASE = "https://kt-report-2025.web.cern.ch"
CERN_KT_WP_API = f"{CERN_KT_BASE}/wp-json/wp/v2"


def fetch_cern_kt_highlights(max_per_page: int = 20) -> dict:
    """
    Fetch CERN 2025 KT Highlights content via the site's WordPress REST API.

    Returns a dict with:
      - 'posts'  : list of highlight articles
      - 'pages'  : list of site pages
      - 'summary': key figures scraped from the landing page
    """
    headers = {"User-Agent": "Mozilla/5.0 (research-bot; contact@example.com)"}
    result = {}

    # 1a. Highlight posts
    posts_url = f"{CERN_KT_WP_API}/posts"
    params = {"per_page": max_per_page, "_fields": "id,date,slug,title,excerpt,link,categories"}
    resp = requests.get(posts_url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    result["posts"] = resp.json()

    # 1b. Pages (Management remarks, Figures, Startups…)
    pages_url = f"{CERN_KT_WP_API}/pages"
    params_p = {"per_page": max_per_page, "_fields": "id,slug,title,link"}
    resp_p = requests.get(pages_url, params=params_p, headers=headers, timeout=15)
    resp_p.raise_for_status()
    result["pages"] = resp_p.json()

    # 1c. Key 2025 figures (hard-coded from the public report)
    result["summary"] = {
        "year": 2025,
        "report_url": CERN_KT_BASE,
        "socio_economic_report_pdf": f"{CERN_KT_BASE}/wp-content/uploads/2026/04/CERN-socio-economic-final.pdf",
        "contracts_signed": 89,
        "contracts_by_type": {
            "Collaborative R&D": 32,
            "Licence": 28,
            "Service/Consultancy": 15,
            "CVC Startup": 8,
            "Contract Research": 3,
            "Co-ownership": 2,
            "Others": 1,
        },
        "agreements_by_partner_type": {
            "Industry": 63,
            "Institute/Laboratory": 18,
            "University": 13,
            "Others": 10,
            "Hospital or biomedical research institution": 3,
        },
        "deep_tech_partners": 60,
        "deep_tech_partner_countries": 18,
        "cvc_startups_joined_2025": 8,
        "cvc_funding_raised_eur": "5M+",
        "director_general": "Mark Thomson",
        "highlight_topics": [
            "MEDICIS: Pioneering radionuclides for precision medicine",
            "CERN and Airbus UpNext expand collaboration",
            "The CERN chips transforming science and society",
        ],
    }

    return result


def download_cern_socio_economic_pdf(dest_path: str = "CERN-socio-economic-2025.pdf") -> str:
    """Download the CERN Socio-Economic Benefits PDF from the 2025 KT report."""
    pdf_url = (
        f"{CERN_KT_BASE}/wp-content/uploads/2026/04/CERN-socio-economic-final.pdf"
    )
    headers = {"User-Agent": "Mozilla/5.0 (research-bot; contact@example.com)"}
    with requests.get(pdf_url, headers=headers, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)
    print(f"PDF saved to: {dest_path}")
    return dest_path


# ─────────────────────────────────────────────────────────────────
# SECTION 2 — OpenAlex 2026 Citation Graph
# Docs  : https://docs.openalex.org
# pyalex: pip install pyalex
# ─────────────────────────────────────────────────────────────────

OPENALEX_BASE = "https://api.openalex.org"

# NOTE: As of February 13 2026, an API key is required.
# Register free at https://openalex.org/api-key
# Then set OPENALEX_API_KEY below (or pass via environment variable).
OPENALEX_API_KEY: Optional[str] = None   # e.g. "your_key_here"


def _oa_headers() -> dict:
    h = {"User-Agent": "mailto:your@email.com"}   # polite-pool header
    if OPENALEX_API_KEY:
        h["Authorization"] = f"Bearer {OPENALEX_API_KEY}"
    return h


# ── 2a. Search works by institution + year ──────────────────────

def get_works_for_institution(
    ror_id: str,
    year: int = 2026,
    max_results: int = 25,
) -> list[dict]:
    """
    Return works published in `year` by an institution identified by its ROR ID.

    Example ROR IDs:
      CERN      → https://ror.org/01ggx4157
      MIT       → https://ror.org/042nb2s44

    Each work dict includes: id, title, doi, publication_year,
    cited_by_count, referenced_works, related_works.
    """
    url = f"{OPENALEX_BASE}/works"
    params = {
        "filter": f"institutions.ror:{ror_id},publication_year:{year}",
        "per_page": min(max_results, 200),
        "select": "id,doi,title,publication_year,cited_by_count,referenced_works,related_works,authorships",
    }
    if OPENALEX_API_KEY:
        params["api_key"] = OPENALEX_API_KEY

    resp = requests.get(url, params=params, headers=_oa_headers(), timeout=20)
    resp.raise_for_status()
    return resp.json().get("results", [])


# ── 2b. Build a local citation graph (ego-network) ─────────────

def build_citation_graph(
    seed_work_ids: list[str],
    depth: int = 1,
    max_references_per_work: int = 50,
) -> dict:
    """
    Build a citation graph starting from a list of OpenAlex work IDs.

    Returns:
      {
        "nodes": {work_id: {"title": ..., "year": ..., "citations": ...}},
        "edges": [(citing_id, cited_id), ...]   # directed: A cites B
      }

    depth=1 : seed → their references  (1 hop)
    depth=2 : seed → references → references of references  (2 hops, slow)
    """
    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str]] = []
    queue = list(seed_work_ids)
    visited: set[str] = set()

    for current_depth in range(depth + 1):
        next_queue: list[str] = []
        for work_id in queue:
            if work_id in visited:
                continue
            visited.add(work_id)

            # Fetch work metadata
            clean_id = work_id.replace("https://openalex.org/", "")
            url = f"{OPENALEX_BASE}/works/{clean_id}"
            params: dict = {"select": "id,title,publication_year,cited_by_count,referenced_works"}
            if OPENALEX_API_KEY:
                params["api_key"] = OPENALEX_API_KEY

            resp = requests.get(url, params=params, headers=_oa_headers(), timeout=15)
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            work = resp.json()

            nodes[work_id] = {
                "title": work.get("title", ""),
                "year": work.get("publication_year"),
                "citations": work.get("cited_by_count", 0),
            }

            # Add edges: this work → referenced works
            refs = work.get("referenced_works", [])[:max_references_per_work]
            for ref_id in refs:
                edges.append((work_id, ref_id))
                if current_depth < depth:
                    next_queue.append(ref_id)

            time.sleep(0.1)   # be polite

        queue = next_queue

    return {"nodes": nodes, "edges": edges}


# ── 2c. Export graph to NetworkX (if installed) ────────────────

def to_networkx(graph: dict):
    """Convert the citation graph dict to a NetworkX DiGraph."""
    try:
        import networkx as nx
    except ImportError:
        raise ImportError("pip install networkx")

    G = nx.DiGraph()
    for node_id, attrs in graph["nodes"].items():
        G.add_node(node_id, **attrs)
    for src, dst in graph["edges"]:
        G.add_edge(src, dst)
    return G


# ── 2d. pyalex convenience wrapper ────────────────────────────

def pyalex_search_cern_2026(max_results: int = 10) -> list:
    """
    Use the pyalex library to search for 2026 CERN publications.
    Requires: pip install pyalex
    """
    try:
        import pyalex
    except ImportError:
        raise ImportError("pip install pyalex")

    if OPENALEX_API_KEY:
        pyalex.config.api_key = OPENALEX_API_KEY
    pyalex.config.email = "your@email.com"   # polite pool

    works = (
        pyalex.Works()
        .filter(
            institutions={"ror": "https://ror.org/01ggx4157"},  # CERN
            publication_year=2026,
        )
        .sort("cited_by_count", descending=True)
        .get(per_page=max_results)
    )
    return works


# ─────────────────────────────────────────────────────────────────
# DEMO — run all sections
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    # ── CERN KT 2025 ─────────────────────────────────────────────
    print("=" * 60)
    print("CERN 2025 Knowledge Transfer Highlights")
    print("=" * 60)

    kt = fetch_cern_kt_highlights()

    summary = kt["summary"]
    print(f"\nReport URL : {summary['report_url']}")
    print(f"Director-General: {summary['director_general']}")
    print(f"Contracts signed (2025): {summary['contracts_signed']}")
    print(f"Deep-tech partners: {summary['deep_tech_partners']} across {summary['deep_tech_partner_countries']} countries")
    print(f"CVC startups joined: {summary['cvc_startups_joined_2025']}")
    print(f"CVC funding raised: €{summary['cvc_funding_raised_eur']}")
    print("\nContracts by type:")
    for k, v in summary["contracts_by_type"].items():
        print(f"  {k:30s}: {v}")
    print("\nTop highlights:")
    for h in summary["highlight_topics"]:
        print(f"  • {h}")

    print(f"\nWordPress posts found: {len(kt['posts'])}")
    for post in kt["posts"][:5]:
        print(f"  [{post['date'][:10]}] {post['title']['rendered']}")
        print(f"    {post['link']}")

    # Uncomment to download the socio-economic PDF:
    # download_cern_socio_economic_pdf("CERN-socio-economic-2025.pdf")

    # ── OpenAlex citation graph ───────────────────────────────────
    print("\n" + "=" * 60)
    print("OpenAlex 2026 Citation Graph — CERN publications")
    print("=" * 60)
    print("\nNOTE: Set OPENALEX_API_KEY at the top of this file.")
    print("      Free key: https://openalex.org/api-key\n")

    cern_ror = "https://ror.org/01ggx4157"
    print(f"Fetching 2026 works for CERN (ROR: {cern_ror}) …")
    works = get_works_for_institution(cern_ror, year=2026, max_results=10)
    print(f"Found {len(works)} works (showing up to 10)\n")

    seed_ids = []
    for w in works:
        print(f"  {w.get('publication_year')} | cit={w.get('cited_by_count'):>5} | {w.get('title','')[:70]}")
        print(f"    {w.get('id')}")
        seed_ids.append(w["id"])

    if seed_ids:
        print(f"\nBuilding 1-hop citation graph from {len(seed_ids)} seed works …")
        graph = build_citation_graph(seed_ids[:3], depth=1, max_references_per_work=20)
        print(f"  Nodes (works): {len(graph['nodes'])}")
        print(f"  Edges (citations): {len(graph['edges'])}")

        # Export to JSON
        with open("citation_graph.json", "w") as f:
            json.dump(graph, f, indent=2)
        print("  Saved → citation_graph.json")

        # Export to NetworkX (optional)
        try:
            G = to_networkx(graph)
            print(f"  NetworkX DiGraph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
        except ImportError:
            print("  (install networkx for graph analysis: pip install networkx)")

    # ── pyalex convenience ──────────────────────────────────────
    print("\n─── pyalex search (optional) ───")
    try:
        pworks = pyalex_search_cern_2026(max_results=5)
        for pw in pworks:
            print(f"  {pw['publication_year']} | {pw['title'][:70]}")
    except ImportError:
        print("  pyalex not installed: pip install pyalex")
    except Exception as e:
        print(f"  pyalex error: {e}")