"""
Access CERN 2025 Knowledge Transfer (KT) Highlights
and build a forward-citation "knowledge spillover" graph from OpenAlex.

Requirements:
    pip install -r requirements.txt

OpenAlex API key (free): https://openalex.org/api-key
  - As of Feb 2026, a key is REQUIRED (the old no-key 100 credits/day tier
    is no longer sufficient for anything beyond a smoke test).
  - Copy .env.example to .env and fill in your key:
        cp .env.example .env          # macOS/Linux
        copy .env.example .env        # Windows
    then edit .env and set OPENALEX_API_KEY=your_key_here.
    .env is gitignored — never commit it or hardcode the key below,
    this repo is public. A plain environment variable (`export
    OPENALEX_API_KEY=...` / `$env:OPENALEX_API_KEY="..."` on PowerShell)
    also works and takes priority if both are set.
"""

import hashlib
import os
import random
import requests
import json
import time
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()   # loads .env into the environment, if present; a no-op otherwise
except ImportError:
    pass   # python-dotenv not installed — .env just won't be picked up automatically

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

    This is the "disclosed" layer of the spillover story: concrete,
    CERN-reported technology-transfer activity (contracts, licences,
    industry partners). It complements — but can't be hard-joined to —
    the citation-based layer in Section 2 below.
    """
    # NOTE: as of Sept 2026 this endpoint returns 401 Unauthorized for
    # everyone (confirmed: {"code":"rest_cannot_access","message":"DRA:
    # Only authenticated users can access the REST API.",...} — "DRA" is
    # almost certainly the "Disable REST API" WordPress plugin, so this
    # is a deliberate server-side lockdown, not a bot/WAF block, and not
    # fixable from the client side. Tracked as #9. Posts/pages are
    # therefore fetched best-effort — each is wrapped so a 401 there
    # doesn't take down the whole function — while `summary` below is a
    # hardcoded transcription of the public report and always returns
    # regardless, so the disclosed-layer stats panel keeps working even
    # with the REST API fully locked down.
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "application/json",
    }
    result = {}

    # 1a. Highlight posts (best-effort — see note above)
    posts_url = f"{CERN_KT_WP_API}/posts"
    params = {"per_page": max_per_page, "_fields": "id,date,slug,title,excerpt,link,categories"}
    try:
        resp = requests.get(posts_url, params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        result["posts"] = resp.json()
    except requests.RequestException as e:
        result["posts"] = []
        result["posts_error"] = str(e)

    # 1b. Pages (Management remarks, Figures, Startups…) (best-effort)
    pages_url = f"{CERN_KT_WP_API}/pages"
    params_p = {"per_page": max_per_page, "_fields": "id,slug,title,link"}
    try:
        resp_p = requests.get(pages_url, params=params_p, headers=headers, timeout=15)
        resp_p.raise_for_status()
        result["pages"] = resp_p.json()
    except requests.RequestException as e:
        result["pages"] = []
        result["pages_error"] = str(e)

    # 1c. Key 2025 figures (hard-coded from the public report — the report
    # itself is a static highlights page, not a data API, so these numbers
    # are transcribed rather than scraped; source URL is included so they
    # can be checked/updated by hand as new reports come out).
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
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    }
    with requests.get(pdf_url, headers=headers, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)
    print(f"PDF saved to: {dest_path}")
    return dest_path


# ─────────────────────────────────────────────────────────────────
# SECTION 2 — OpenAlex knowledge-spillover graph
# Docs  : https://docs.openalex.org
#
# Methodology note: "spillover" is measured here as FORWARD citation —
# who cites CERN's published work afterwards, and how far that citation
# travels from CERN's home field (Physical Sciences) and home institution.
# This is the standard econ-of-innovation sense of the term (cf. Jaffe,
# Trajtenberg & Henderson's patent-citation approach), and it is the
# opposite direction from a work's own reference list.
#
# `build_reference_graph` at the bottom of this section is kept for
# context: it's the *backward* graph (what CERN cites) from the first
# version of this project. That shows absorption, not diffusion, so it's
# no longer the default pipeline — but it's cheap to compute alongside
# the spillover graph and is occasionally useful context.
# ─────────────────────────────────────────────────────────────────

OPENALEX_BASE = "https://api.openalex.org"
CERN_ROR = "https://ror.org/01ggx4157"

# CERN's home domain in OpenAlex's 4-domain topic hierarchy
# (Physical Sciences / Life Sciences / Health Sciences / Social Sciences).
# A citing work outside this domain is the clearest sign of cross-field
# spillover.
CERN_HOME_DOMAIN = "Physical Sciences"

# As of Feb 2026 OpenAlex requires an API key for any real usage volume.
# Set OPENALEX_API_KEY as an environment variable rather than hardcoding
# it here (this repo is public).
OPENALEX_API_KEY: Optional[str] = os.environ.get("OPENALEX_API_KEY")

# On-disk response cache: avoids re-fetching identical /works queries
# across repeated pipeline runs (e.g. re-rendering the visualisation
# after tweaking colours shouldn't re-hit the API for the same graph).
CACHE_DIR = Path(__file__).parent / ".cache" / "openalex"

# Retry/backoff for rate limits (429) and transient server/network errors.
DEFAULT_MAX_RETRIES = 5
DEFAULT_BACKOFF_BASE = 1.0   # seconds; doubles each retry, plus jitter


def _oa_headers() -> dict:
    h = {"User-Agent": "mailto:your@email.com"}   # polite-pool header
    if OPENALEX_API_KEY:
        h["Authorization"] = f"Bearer {OPENALEX_API_KEY}"
    return h


def _oa_params(extra: dict) -> dict:
    params = dict(extra)
    if OPENALEX_API_KEY:
        params["api_key"] = OPENALEX_API_KEY
    return params


def require_api_key() -> None:
    """Raise a clear error early if no OpenAlex key is configured."""
    if not OPENALEX_API_KEY:
        raise RuntimeError(
            "No OpenAlex API key found. OpenAlex has required a key since "
            "Feb 2026. Get a free one at https://openalex.org/api-key, then "
            "either:\n"
            "  1) copy .env.example to .env and fill in OPENALEX_API_KEY, or\n"
            "  2) set it as an environment variable for this session, e.g.\n"
            "     export OPENALEX_API_KEY=\"your_key_here\"      (macOS/Linux)\n"
            "     $env:OPENALEX_API_KEY=\"your_key_here\"        (PowerShell)\n"
            "then re-run this script."
        )


def _clean_id(work_id: str) -> str:
    """Strip the https://openalex.org/ prefix, if present."""
    return work_id.replace("https://openalex.org/", "")


# ── Retry with backoff ──────────────────────────────────────────────

def _request_with_backoff(
    url: str,
    params: dict,
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout: int = 20,
) -> requests.Response:
    """
    GET `url` with exponential backoff on rate limits (429) and
    transient server/network errors (5xx, connection/timeout errors).

    Honours the `Retry-After` header when present (OpenAlex sends this
    on 429s); otherwise backs off as DEFAULT_BACKOFF_BASE * 2**attempt,
    plus a little random jitter so parallel/repeated runs don't retry
    in lockstep. Non-retryable errors (4xx other than 429) raise
    immediately via raise_for_status().
    """
    last_exc: Optional[Exception] = None

    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, headers=_oa_headers(), timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as e:
            last_exc = e
            resp = None
        else:
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = requests.HTTPError(
                    f"{resp.status_code} response from {url}", response=resp
                )
            else:
                resp.raise_for_status()   # raises on non-retryable 4xx
                return resp

        if attempt == max_retries - 1:
            break   # out of retries — fall through to raise below

        retry_after = None
        if resp is not None:
            retry_after = resp.headers.get("Retry-After")
        if retry_after is not None:
            try:
                wait = float(retry_after)
            except ValueError:
                wait = DEFAULT_BACKOFF_BASE * (2 ** attempt)
        else:
            wait = DEFAULT_BACKOFF_BASE * (2 ** attempt)
        wait += random.uniform(0, 0.5)   # jitter

        status_note = f"HTTP {resp.status_code}" if resp is not None else type(last_exc).__name__
        print(f"    ⚠  {status_note}, retrying in {wait:.1f}s (attempt {attempt + 1}/{max_retries}) …")
        time.sleep(wait)

    # Retries exhausted — surface the last known failure.
    if resp is not None:
        resp.raise_for_status()   # will raise (status is 429/5xx)
    raise last_exc if last_exc is not None else RuntimeError(f"Request to {url} failed with no response")


# ── On-disk response cache ──────────────────────────────────────────

def _cache_key(url: str, params: dict, max_results: int) -> str:
    """
    Stable hash for a logical query, independent of pagination state
    (cursor) and volatile/non-semantic params (api_key, per_page).
    """
    stable = {k: v for k, v in params.items() if k not in ("api_key", "cursor", "per_page")}
    stable["max_results"] = max_results
    payload = json.dumps({"url": url, "params": stable}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cache_path(key: str) -> Path:
    return CACHE_DIR / f"{key}.json"


def _cache_load(key: str) -> Optional[list[dict]]:
    path = _cache_path(key)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None   # corrupt/partial cache file — treat as a miss


def _cache_save(key: str, results: list[dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(key)
    tmp_path = path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(results, f)
    tmp_path.replace(path)   # atomic-ish: avoids leaving a half-written cache file


def clear_cache() -> int:
    """Delete all cached OpenAlex responses. Returns the number of files removed."""
    if not CACHE_DIR.exists():
        return 0
    removed = 0
    for f in CACHE_DIR.glob("*.json"):
        f.unlink()
        removed += 1
    return removed


def _paginate_works(url: str, params: dict, max_results: int, use_cache: bool = True) -> list[dict]:
    """
    Cursor-paginate an OpenAlex /works query until max_results are collected
    or results run out. per_page is capped at 200 per OpenAlex's own limit.

    When use_cache is True, the full collected result set is cached on
    disk keyed by the logical query (url + filter/sort/select + max_results),
    and reused on subsequent calls without hitting the network at all.
    """
    cache_key = _cache_key(url, params, max_results) if use_cache else None
    if cache_key is not None:
        cached = _cache_load(cache_key)
        if cached is not None:
            return cached[:max_results]

    collected: list[dict] = []
    params = dict(params)
    params["per_page"] = min(max_results, 200)
    cursor = "*"

    while len(collected) < max_results:
        params["cursor"] = cursor
        resp = _request_with_backoff(url, params)
        data = resp.json()
        results = data.get("results", [])
        collected.extend(results)

        cursor = data.get("meta", {}).get("next_cursor")
        if not cursor or not results:
            break
        time.sleep(0.1)   # be polite

    collected = collected[:max_results]
    if cache_key is not None:
        _cache_save(cache_key, collected)
    return collected


# ── 2a. CERN's own publication corpus (the "seed" works) ──────────

def get_cern_works(
    ror_id: str = CERN_ROR,
    year_start: int = 2016,
    year_end: int = 2025,
    max_results: int = 200,
    use_cache: bool = True,
) -> list[dict]:
    """
    Fetch CERN-affiliated works published in [year_start, year_end],
    sorted by citation count (descending) so the most-cited — and
    therefore most likely to have accumulated interesting downstream
    citations — come first.

    A multi-year window matters here specifically because we're about
    to look at *forward* citations: a paper published last month hasn't
    had time to be cited by anyone yet, spillover or otherwise.

    Each work dict includes: id, doi, title, publication_year,
    cited_by_count, primary_topic (domain/field/subfield/topic).
    """
    url = f"{OPENALEX_BASE}/works"
    params = _oa_params({
        "filter": (
            f"institutions.ror:{ror_id},"
            f"from_publication_date:{year_start}-01-01,"
            f"to_publication_date:{year_end}-12-31"
        ),
        "sort": "cited_by_count:desc",
        "select": "id,doi,title,publication_year,cited_by_count,primary_topic,referenced_works",
    })
    return _paginate_works(url, params, max_results, use_cache=use_cache)


# ── 2b. Forward citations — who cites a given CERN work ────────────

def get_citing_works(work_id: str, max_results: int = 50, use_cache: bool = True) -> list[dict]:
    """
    Return works that cite `work_id` (forward citations).

    Uses OpenAlex's `cites` filter, which returns works whose reference
    list includes the given work — i.e. the direction knowledge flows
    OUT of CERN, not the direction CERN's own papers cite.
    """
    url = f"{OPENALEX_BASE}/works"
    params = _oa_params({
        "filter": f"cites:{_clean_id(work_id)}",
        "sort": "cited_by_count:desc",
        "select": "id,title,publication_year,cited_by_count,primary_topic,authorships",
    })
    return _paginate_works(url, params, max_results, use_cache=use_cache)


def _topic_domain(work: dict) -> Optional[str]:
    topic = work.get("primary_topic") or {}
    domain = topic.get("domain") or {}
    return domain.get("display_name")


def _topic_field(work: dict) -> Optional[str]:
    topic = work.get("primary_topic") or {}
    field = topic.get("field") or {}
    return field.get("display_name")


def _institution_attrs(work: dict) -> tuple[set[str], set[str], bool]:
    """
    Pull the set of institution types and countries across all authorships
    of a work, plus whether any affiliated institution is CERN itself
    (so self-citations from CERN authors can be flagged/excluded).
    """
    types: set[str] = set()
    countries: set[str] = set()
    is_cern = False
    for authorship in work.get("authorships", []):
        for inst in authorship.get("institutions", []):
            if inst.get("type"):
                types.add(inst["type"])
            if inst.get("country_code"):
                countries.add(inst["country_code"])
            if inst.get("ror") == CERN_ROR:
                is_cern = True
    return types, countries, is_cern


# ── 2c. Build the spillover graph ───────────────────────────────────

def build_spillover_graph(
    seed_works: list[dict],
    max_citing_per_work: int = 50,
    home_domain: str = CERN_HOME_DOMAIN,
    exclude_cern_self_citations: bool = True,
    use_cache: bool = True,
) -> dict:
    """
    Build a directed knowledge-spillover graph:

      seed CERN work  →  work that later cites it

    Returns:
      {
        "nodes": {
          work_id: {
            "title": str, "year": int, "citations": int,
            "kind": "cern" | "citing",
            "domain": str | None,       # OpenAlex top-level domain
            "field": str | None,        # OpenAlex field (finer-grained)
            "institution_types": [str], # e.g. ["education", "company"]
            "countries": [str],         # ISO country codes
          }
        },
        "edges": [(cern_work_id, citing_work_id), ...]
      }

    seed_works should be dicts as returned by get_cern_works (they're
    used directly as the "cern" nodes, so no extra API calls are spent
    re-fetching them).
    """
    require_api_key()

    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str]] = []

    for seed in seed_works:
        seed_id = seed["id"]
        nodes[seed_id] = {
            "title": seed.get("title", ""),
            "year": seed.get("publication_year"),
            "citations": seed.get("cited_by_count", 0),
            "kind": "cern",
            "domain": _topic_domain(seed),
            "field": _topic_field(seed),
            "institution_types": ["facility"],
            "countries": ["CH", "FR"],   # CERN straddles the CH/FR border
        }

        print(f"  Fetching citing works for: {(seed.get('title') or seed_id)[:60]}")
        citing = get_citing_works(seed_id, max_results=max_citing_per_work, use_cache=use_cache)

        for work in citing:
            work_id = work["id"]
            types, countries, is_cern = _institution_attrs(work)

            if exclude_cern_self_citations and is_cern:
                continue

            # Merge rather than overwrite: the same citing work can appear
            # under multiple CERN seeds.
            existing = nodes.get(work_id)
            if existing is None:
                nodes[work_id] = {
                    "title": work.get("title", ""),
                    "year": work.get("publication_year"),
                    "citations": work.get("cited_by_count", 0),
                    "kind": "citing",
                    "domain": _topic_domain(work),
                    "field": _topic_field(work),
                    "institution_types": sorted(types),
                    "countries": sorted(countries),
                }
            edges.append((seed_id, work_id))

        time.sleep(0.1)   # be polite between seeds

    return {"nodes": nodes, "edges": edges, "home_domain": home_domain}


def compute_spillover_metrics(graph: dict, home_domain: str = CERN_HOME_DOMAIN) -> dict:
    """
    Summarise the spillover graph into a handful of headline numbers:
    what share of citations cross out of CERN's home domain, which
    domains/countries/institution types receive them, etc.
    """
    citing_nodes = [n for n in graph["nodes"].values() if n["kind"] == "citing"]
    total = len(citing_nodes)

    domain_counts: dict[str, int] = {}
    country_counts: dict[str, int] = {}
    type_counts: dict[str, int] = {}
    cross_domain = 0
    company_cited = 0

    for n in citing_nodes:
        domain = n.get("domain") or "Unknown"
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        if domain != home_domain:
            cross_domain += 1

        for c in n.get("countries", []):
            country_counts[c] = country_counts.get(c, 0) + 1

        for t in n.get("institution_types", []):
            type_counts[t] = type_counts.get(t, 0) + 1
        if "company" in n.get("institution_types", []):
            company_cited += 1

    return {
        "total_citing_works": total,
        "cross_domain_count": cross_domain,
        "cross_domain_share": round(cross_domain / total, 3) if total else 0.0,
        "company_cited_count": company_cited,
        "company_cited_share": round(company_cited / total, 3) if total else 0.0,
        "by_domain": dict(sorted(domain_counts.items(), key=lambda kv: -kv[1])),
        "by_country": dict(sorted(country_counts.items(), key=lambda kv: -kv[1])[:10]),
        "by_institution_type": dict(sorted(type_counts.items(), key=lambda kv: -kv[1])),
    }


# ── 2d. Legacy: backward reference graph (what CERN cites) ─────────
# Kept for context/comparison — this is the ORIGINAL approach from the
# first version of this project. It shows what CERN's research is built
# on (absorption), which is methodologically the opposite of spillover
# (diffusion outward). Not used by run_pipeline.py by default.

def build_reference_graph(
    seed_works: list[dict],
    max_references_per_work: int = 50,
) -> dict:
    """
    Build a backward citation graph: seed CERN work → works it references.
    See the module-level note above on why this isn't "spillover".
    """
    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str]] = []

    for seed in seed_works:
        seed_id = seed["id"]
        nodes[seed_id] = {
            "title": seed.get("title", ""),
            "year": seed.get("publication_year"),
            "citations": seed.get("cited_by_count", 0),
        }
        refs = seed.get("referenced_works", [])[:max_references_per_work]
        for ref_id in refs:
            edges.append((seed_id, ref_id))

    return {"nodes": nodes, "edges": edges}


# ── 2e. Export graph to NetworkX (if installed) ────────────────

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


# ── 2f. pyalex convenience wrapper ────────────────────────────

def pyalex_search_cern(year: int = 2025, max_results: int = 10) -> list:
    """
    Use the pyalex library to search for CERN publications in a given year.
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
            institutions={"ror": CERN_ROR},
            publication_year=year,
        )
        .sort("cited_by_count", descending=True)
        .get(per_page=max_results)
    )
    return works


# ─────────────────────────────────────────────────────────────────
# DEMO — run a small end-to-end smoke test
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    # ── CERN KT 2025 ─────────────────────────────────────────────
    print("=" * 60)
    print("CERN 2025 Knowledge Transfer Highlights")
    print("=" * 60)

    # Not fatal to the rest of the demo if this fails — the KT report
    # site is a separate, sometimes-flaky third-party dependency (see
    # the note above fetch_cern_kt_highlights re: the Sept 2026 401s).
    try:
        kt = fetch_cern_kt_highlights()
    except requests.RequestException as e:
        print(f"  ⚠  Could not fetch CERN KT highlights ({e}); skipping this section.")
        kt = None

    if kt is not None:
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

        if kt.get("posts_error"):
            print(f"\n⚠  WordPress posts/pages unavailable ({kt['posts_error']}); "
                  f"figures above are from the transcribed summary only.")
        else:
            print(f"\nWordPress posts found: {len(kt['posts'])}")
            for post in kt["posts"][:5]:
                print(f"  [{post['date'][:10]}] {post['title']['rendered']}")
                print(f"    {post['link']}")

    # ── OpenAlex knowledge-spillover graph ─────────────────────────
    print("\n" + "=" * 60)
    print("OpenAlex — CERN Knowledge Spillover (forward citations)")
    print("=" * 60)

    try:
        require_api_key()
    except RuntimeError as e:
        print(f"\n{e}")
        raise SystemExit(1)

    print(f"\nFetching 2016-2025 works for CERN …")
    works = get_cern_works(year_start=2016, year_end=2025, max_results=10)
    print(f"Found {len(works)} works (showing top 10 by citations)\n")

    for w in works:
        print(f"  {w.get('publication_year')} | cit={w.get('cited_by_count'):>5} | {(w.get('title') or '')[:70]}")

    if works:
        print(f"\nBuilding spillover graph from {min(3, len(works))} seed works …")
        graph = build_spillover_graph(works[:3], max_citing_per_work=20)
        print(f"  Nodes: {len(graph['nodes'])}  Edges: {len(graph['edges'])}")

        metrics = compute_spillover_metrics(graph)
        print(f"  Cross-domain share: {metrics['cross_domain_share']:.0%}")
        print(f"  By domain: {metrics['by_domain']}")

        with open("citation_graph.json", "w") as f:
            json.dump(graph, f, indent=2)
        print("  Saved → citation_graph.json")
