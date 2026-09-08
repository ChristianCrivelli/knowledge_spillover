# knowledge_spillover

**Does CERN's research spill over beyond physics — and beyond CERN itself?**

This project builds a "knowledge spillover" graph for CERN: it traces who cites CERN's
published research after the fact, and how far those citations travel from CERN's home
field and home institution. It combines that citation-inferred signal with CERN's own
disclosed Knowledge Transfer (KT) activity — contracts, licences, industry partners — as
a second, descriptive layer. The result is an interactive network visualization plus a
handful of headline spillover metrics.

This is a portfolio piece built to demonstrate genuine engagement with CERN's Knowledge
Transfer mission, not a comparative or general-purpose bibliometrics tool — see [Scope](#scope).

## Key findings

A run against CERN's 15 most-cited 2016–2025 publications (Planck cosmological results,
the Particle Data Group's *Review of Particle Physics*, Geant4, PDF4LHC, the
Electron-Ion Collider white paper, and others) produced a graph of **493 nodes and 574
forward-citation edges**, covering 478 classified citing works:

- **Cross-domain spillover: 2%** of citing works fall outside Physical Sciences (467
  stayed in Physical Sciences, 10 landed in Health Sciences, 1 in Social Sciences).
  Spillover from CERN's most-cited work is real but narrow — plausibly concentrated in
  things like the MEDICIS radionuclide-medicine line CERN's own KT reporting
  highlights, rather than diffuse across many fields.
- **Company-cited share: 9%** of citing works have at least one company affiliation —
  a concrete industry-diffusion signal distinct from citations that stay inside
  academia.
- **Geographic reach:** citing works span dozens of countries, led by the US, Germany,
  Italy, France, and the UK, with meaningful representation from China, Switzerland,
  Canada, and Poland.

These figures depend on seed count, year window, and how many citing works are pulled
per seed (see [Usage](#usage)) — they're a first real snapshot, not a fixed result.
Re-run the pipeline to reproduce or refresh them.

## Objective

Most citation-based analyses of a research institution look *backward*: what did this
institution's papers cite, i.e. what body of prior work were they built on? That measures
**absorption** — what CERN took in.

This project looks the other way. For a set of CERN's own publications, it asks: **who
cited these works afterward, and where did they come from?** That's **diffusion** — what
CERN's research put out into the world. A citation landing outside CERN's home domain
(Physical Sciences), or from a company rather than an academic institution, or from a
country with no direct CERN affiliation, is a concrete, individually inspectable data
point of knowledge moving outward from CERN into other fields, industry, and geographies.

## Methodology

The graph combines two layers that are conceptually related but can't be hard-joined by
ID — one is a live-computed citation graph, the other a set of disclosed figures from a
public report.

### 1. Citation-inferred layer (primary, quantitative)

Built entirely from [OpenAlex](https://openalex.org), a free, open catalog of scholarly
works:

1. **Seed works** — fetch CERN-affiliated publications (`institutions.ror` matched
   against CERN's ROR ID) over a multi-year window, sorted by citation count. The top N
   most-cited works become the seeds. The window needs to be wide (years, not months):
   forward citations take time to accumulate, so a paper published last month simply
   hasn't been cited by anyone yet, spillover or otherwise.
2. **Forward citations** — for each seed, fetch the works that cite it afterward, using
   OpenAlex's `filter=cites:{id}`. This is the citation graph's actual direction: seed
   work → later citer. It's the opposite of a paper's own reference list, which is what
   most citation-graph tooling defaults to.
3. **Classification** — every citing work is tagged by:
   - **Domain**, from OpenAlex's four-way topic hierarchy (Physical Sciences / Life
     Sciences / Health Sciences / Social Sciences). A citation landing outside Physical
     Sciences is the clearest single signal of cross-field spillover.
   - **Institution type** (education, company, healthcare, government, facility, etc.),
     from the citing authors' affiliations. A "company" hit is a concrete
     industry-diffusion signal, distinct from spillover that stays inside academia.
   - **Country**, from the same affiliation data — geographic reach.
4. **Metrics** — the classified graph rolls up into headline numbers: cross-domain
   citation share, share of citing works with at least one company affiliation, and the
   top receiving domains and countries.

The original (pre-rewrite) version of this project computed the reverse graph — what
CERN's papers cite — which is kept in `ingestion.py` as `build_reference_graph()` purely
for methodological contrast. It is not used by the default pipeline, because it measures
absorption, not spillover.

### 2. Disclosed layer (descriptive, narrative anchor)

CERN publishes its own annual Knowledge Transfer highlights: contracts signed, licences
granted, industry partners by sector and country, deep-tech partners, and CVC (venture)
startups. This project pulls a transcribed snapshot of the 2025 figures (contracts
signed, partner counts, headline startup activity) and renders them alongside the
citation graph as a second panel.

This layer can't be joined to the citation graph by ID — a KT contract and a citation
are different kinds of evidence — but together they tell a more complete story: the
citation graph shows *statistical* diffusion across a broad set of papers, while the KT
figures show *concrete*, named instances of the same underlying pattern (e.g. the
MEDICIS radionuclide-medicine work cited in the KT highlights).

> **Note:** as of September 2026, CERN's KT report site has locked down its WordPress
> REST API to authenticated users only (a deliberate server-side change, not a bug in
> this code — confirmed via the API's own error response). The transcribed headline
> figures still render regardless, but the live list of recent KT article links no
> longer does. See [Known limitations](#known-limitations).

## Scope

CERN only. There's no comparative institution (ESA, Fermilab, or similar) in this
version — the goal is a focused, defensible analysis of one institution rather than a
broad benchmarking tool.

## Architecture

| File | Purpose |
|---|---|
| `ingestion.py` | All data fetching: CERN KT highlights (Section 1) and the OpenAlex spillover graph (Section 2) — seed works, forward citations, classification, graph construction, and metrics. Includes on-disk response caching and retry-with-backoff for OpenAlex requests. |
| `run_pipeline.py` | End-to-end CLI: fetch seeds → build the spillover graph → compute metrics → fold in KT highlights → render the HTML visualization. |
| `visualisation.py` | Renders the graph as an interactive [Pyvis](https://pyvis.readthedocs.io/) network, plus a legend and stats panel. |
| `.env.example` | Template for your OpenAlex API key. Copy to `.env` and fill in — never commit the real key. |
| `requirements.txt` | Python dependencies. |

## Setup

```bash
pip install -r requirements.txt
```

OpenAlex has required a free API key since February 2026. [Get one here](https://openalex.org/api-key),
then:

```bash
cp .env.example .env      # macOS/Linux
copy .env.example .env    # Windows
```

Edit `.env` and set `OPENALEX_API_KEY=your_key_here`. (A plain environment variable
also works and takes priority if both are set.)

## Usage

```bash
python run_pipeline.py                                  # defaults: CERN, 2016-2025, 15 seeds
python run_pipeline.py --year-start 2010 --year-end 2025
python run_pipeline.py --seeds 20 --max-citing 100       # larger, slower crawl
python run_pipeline.py --skip-fetch                      # reuse an existing citation_graph.json
python run_pipeline.py --no-kt                           # skip the KT-highlights panel
python run_pipeline.py --no-cache                        # bypass the on-disk response cache
python run_pipeline.py --clear-cache                     # wipe cached responses, then run fresh
```

| Flag | Default | Meaning |
|---|---|---|
| `--ror` | CERN's ROR (`01ggx4157`) | Seed institution, by [ROR](https://ror.org) ID |
| `--year-start` / `--year-end` | 2016 / 2025 | Publication year window for seed works |
| `--seeds` | 15 | Number of top-cited CERN works used as seeds |
| `--max-citing` | 50 | Max citing works fetched per seed |
| `--skip-fetch` | off | Load an existing `citation_graph.json` instead of hitting the API |
| `--no-kt` | off | Skip the CERN KT highlights panel entirely |
| `--output` | `citation_graph.html` | Output path for the rendered visualization |
| `--no-cache` | off | Bypass the on-disk OpenAlex response cache for this run |
| `--clear-cache` | off | Delete all cached responses before running |

Repeated runs against the same query are served from a local cache
(`.cache/openalex/`, gitignored) instead of re-hitting the API, and OpenAlex rate
limits (HTTP 429) or transient server errors are retried automatically with
exponential backoff.

Running `python ingestion.py` directly executes a small end-to-end smoke test
(KT highlights + a 3-seed citation graph) without going through the full CLI.

## What the visualization shows

Opening the generated HTML in a browser shows an interactive, force-directed network:

- **Blue nodes** — CERN's seed papers.
- **Orange nodes** — citing works *outside* CERN's home domain (Physical Sciences) —
  the headline cross-domain spillover signal.
- **Green nodes** — citing works still *inside* Physical Sciences (citation stayed
  close to home).
- **White ring around a node** — that citing work has at least one company
  affiliation (industry-diffusion signal), shown as a secondary encoding rather than
  a fourth color, to keep the palette accessible.
- **Node size** — proportional to the citing work's own citation count.
- **Arrows** point from a CERN seed to a work that later cited it — the direction
  knowledge flows *out of* CERN, not a reference list.
- A **stats panel** (when KT data is available) shows the citation-based headline
  metrics alongside CERN's disclosed 2025 KT figures.

Hovering over any node shows its title, year, citation count, domain, institution
type(s), and country/ies.

## Known limitations

- **CERN's KT report REST API is currently locked down** (server-side, as of Sept
  2026) — the transcribed headline figures still render, but the live "recent
  articles" list does not. See `ingestion.py`'s `fetch_cern_kt_highlights()`.
- **Forward-citation counts are naturally lower for recent papers** — a paper needs
  time to accumulate citations, so very recent CERN publications will show few or no
  citing works regardless of actual influence. This is why the default year window is
  wide (2016–2025) rather than the most recent year alone.
- **Country and institution-type data reflects the *citing* work's authorship, not
  a verified endorsement of CERN's influence** — a citation is evidence of
  awareness/relevance, not proof of technology transfer. The disclosed KT layer is
  what carries the concrete, verified transfer activity.
- **CERN's own member/associate states are not distinguished from other countries**
  in the country breakdown — a deliberate simplification (raw ISO country codes only)
  to avoid maintaining a list that changes over time; see the project's issue tracker
  for the reasoning.

## Roadmap

Open enhancements and known issues are tracked in this repo's
[GitHub Issues](https://github.com/ChristianCrivelli/knowledge_spillover/issues),
including a logged design sketch for a possible third layer (patent citations,
Jaffe/Trajtenberg-style) as a future stretch goal.
