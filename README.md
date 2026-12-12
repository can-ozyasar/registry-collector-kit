# Registry Collector Kit

[![CI](https://img.shields.io/badge/CI-pytest%20%2B%20ruff-2e8b57)](#)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A modular, polite Python SDK for **collecting company records from public business registries and trade associations** with **verbatim evidence grounding** and **strict schema validation**.

---

## Architecture

```mermaid
flowchart LR
    A["Official APIs<br/>(UK Companies House, INSEE Sirene, France, Norway, US Socrata)"] --> C["Normalized Candidate / Company"]
    B["Config-Driven Directory Scraper<br/>(JSON CSS Selectors + robots.txt)"] --> C
    C --> D["Polite Cached Fetcher<br/>(robots.txt + Per-Host Delay + SHA-256 Cache)"]
    D --> E["Deterministic Contact Ladder<br/>(JSON-LD, mailto/tel, Regex)"]
    E --> F["Grounding & Validation<br/>(Quote-in-Text + E.164 + Role-Email Filter)"]
```

---

## Key Capabilities

1. **Config-Driven Chamber/Directory Framework (`registry_kit.chambers`):**
   - `BaseChamberScraper` handles session retries, `robots.txt` parsing, per-request jitter, pagination loop detection, and transactional SQLite + append-only CSV storage with cursor resume.
   - `GenericChamberScraper` enables onboarding new HTML directories purely via JSON CSS selector configs (`configs/example.json`) with zero new Python code.
2. **Official Registry API Adapters (`registry_kit.chambers` & `registry_kit.adapters`):**
   - **UK Companies House** (`CompaniesHouseSource`): offset-paginated REST client with HTTP Basic auth and rate limiting.
   - **France INSEE Sirene & Recherche d'entreprises** (`InseeSireneSource`, `adapters/france.py`): cursor-paginated NAF queries filtering non-diffusible or closed entities.
   - **Norway Enhetsregisteret** (`adapters/norway.py`): stratified alphabetical page sampling with bankruptcy estate (`KBO`), sole proprietor (`ENK`), and zero-employee shell filtering.
   - **US Connecticut Business Registry** (`adapters/us_connecticut.py`): SODA API adapter filtering personal-name single-member LLCs.
3. **Evidence-First Extraction & Validation (`registry_kit.extraction`):**
   - `PoliteFetcher`: honors `robots.txt`, enforces per-host crawl delays, caps page size, and persists deterministic SHA-256 response caches.
   - `CompanyRecord` (`schema.py`): Pydantic model that rejects any populated contact field lacking a verbatim `evidence` quote.
   - `extract.py` & `finalize.py`: extracts JSON-LD / `mailto:` / `tel:` / regex contacts, validates E.164 phone numbers (`phonenumbers`), and drops consumer freemail or personal addresses (`john.doe@`).

---

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Run unit & mock integration tests
pytest -v

# Scrape a configured directory (with resume and robots.txt compliance)
python -m registry_kit.chambers --config configs/example.json --output-dir outputs --resume

# Query UK Companies House official API
export COMPANIES_HOUSE_API_KEY="your_key"
python -m registry_kit.chambers.api_cli companies-house --sic 46150,46499 --resume
```

---

## Project Layout

```text
src/registry_kit/
├── schema.py                      # Pydantic CompanyRecord (evidence-required) & Candidate
├── chambers/
│   ├── base.py                    # BaseChamberScraper (retries, jitter, robots.txt, loop guard)
│   ├── generic.py                 # JSON-driven GenericChamberScraper + SiteConfig
│   ├── storage.py                 # Transactional SQLite deduplication + append-only CSV + resume state
│   ├── api_base.py                # Cursor-paginated BaseApiSource
│   ├── companies_house.py         # UK Companies House REST adapter
│   ├── insee_sirene.py            # France INSEE Sirene REST adapter
│   └── cli.py & api_cli.py        # CLI entry points
├── adapters/
│   ├── france.py                  # Recherche d'entreprises open API adapter
│   ├── norway.py                  # Enhetsregisteret stratified sampler & shell filter
│   └── us_connecticut.py          # Socrata SODA adapter with personal-LLC heuristic
└── extraction/
    ├── fetch.py                   # PoliteFetcher (robots.txt, rate limit, disk cache)
    ├── grounding.py               # Verbatim quote-in-text verification
    ├── contacts.py                # Syntax email & E.164 phone normalization
    ├── extract.py                 # JSON-LD + mailto/tel + regex extraction
    ├── finalize.py                # Uniform normalization & freemail/personal drop logging
    └── website.py                 # Candidate domain generator & RapidFuzz identity matching
```
