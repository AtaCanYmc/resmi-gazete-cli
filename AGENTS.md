# AGENTS.md

## Project

`resmi-gazete-cli`: async Python SDK + Click/Rich CLI + FastMCP stdio server scraping T.C. Resmi Gazete (`resmigazete.gov.tr`). Single package `resmi_gazete_cli` (no monorepo). Python >=3.10, Pydantic v2, httpx, hatchling. Repo prose/docs/docstrings are in **Turkish**; git messages use English **Conventional Commits**. Version is managed by release-please.

## Setup

- Use repo-local `.venv`; the Makefile auto-prefers `.venv/bin/python`. `make install` (`pip install -e ".[mcp,dev]"`; create `.venv` first with `python3 -m venv .venv`).
- Fully offline test suite: no network, services, env vars, or `.env` needed; HTTP is mocked; no fixture files.

## Commands

- `make ci` = `lint` + `test` + `build`.
- `make lint`: two flake8 passes; only `--select=E9,F63,F7,F82` fails; second pass `--exit-zero`. `.flake8`: max-line-length=120 (CI advisory uses 127), ignore `E203,W503`, excludes `.venv/build/dist`.
- `make test` (`pytest -v`); pytest-asyncio `asyncio_mode=auto`, `testpaths=["tests"]`, `pythonpath=["."]`. CI runs plain `pytest` on Python 3.10–3.12.
- Single test: `.venv/bin/python -m pytest tests/test_cli.py::test_cli_version -v` or `-k <name>`.
- `make build`: `python -m build` + `twine check --strict dist/*` (needs `build`, `twine`).
- `make docs` runs `scripts/build_site.py`: copies `site/` and renders `docs/*.md` into `_site/` (gitignored). `make serve-docs` builds and serves it; Pages deploys `_site/`. New docs pages must be added to `PAGES` in the script. The build fails on broken internal links.

## Architecture

- `resmi_gazete_cli/scraper/` core: `client.py` `ResmiGazeteClient`, `models.py` Pydantic models (`GazetteItem`, `DailyGazette`, `SearchCriteria`, `SearchResultItem`, `SearchResponse`, `GazetteDocument`), `parser.py` `parse_gazette_html`, `security.py` SSRF/size guards. `cli/main.py` `cli` Click group. `mcp/server.py` FastMCP. CLI/MCP are thin wrappers over `ResmiGazeteClient`. `resmi_gazete_cli/__init__.py` re-exports SDK names + `__version__`.
- Also `storage/` (SQLite archive, FTS5), `watch/` (rules, notifiers, feeds, scheduler), `tui/` (Textual).
- Entry points: `resmi-gazete-cli` and `rgazete` -> `cli.main:cli`; `resmi-gazete-mcp` -> `mcp.server:main` (or `python -m resmi_gazete_cli.mcp.server`). Bare `resmi-gazete-cli` invokes `daily`. MCP server name `Resmi Gazete MCP Sunucusu`, tools `get_todays_gazette`, `get_gazette_by_date`, `search_gazette`, `get_document_content`, `list_gazette_issues`, `get_archive_status`. `mcp` lib compat shim: `mcp.server.mcpserver.MCPServer` else `mcp.server.fastmcp.FastMCP` (`mcp` extra, not a core dependency).
- `ResmiGazeteClient` is an async context manager sharing one connection pool; used without `async with`, each call opens its own `httpx.AsyncClient`. `BASE_URL=https://resmigazete.gov.tr`, `FILTER_ENDPOINT=.../Home/Filter`, `get_gazette_by_date` -> `/fihrist?tarih=...&mukerrer=...`, search -> DataTables POST JSON.
- Errors are in-band, not raised: check `.error` on `DailyGazette`/`SearchResponse`/`GazetteDocument`; PDF text needs the `pdf` extra; without it `icerik` holds install guidance. CLI exits 1 on scraper errors, 2 on usage errors.
- Dates accept `GG.AA.YYYY`, `GG/AA/YYYY`, `YYYY-MM-DD`, `datetime.date`; `normalize_iso_date`, `to_tr_date_format`, `safe_iso_date`. Turkish case folding `tr_lower` (İ->i, I->ı). `MEVZUAT_ALIASES` / `MUKERRER_ALIASES` map names to codes (`kanun=0010`, `teblig=0500`, `yonetmelik=0450.01`, `cb-karar=0010.04`, `aym=0540`, `HAYIR/EVET/EVET2`, ...). `SearchCriteria` field names are Turkish (`kelime`, `baslangic_tarihi`, `mevzuat_turu`, `page_size<=100`). CLI `daily -d/-m/-c/-j`, `search -f table|json|md`.
- Parser expects Resmi Gazete markup: `div.tarih`, `div.html-content`, `div.html-title`, `div.html-subtitle`, `div.fihrist-item`, Turkish `18 Kasım 2026 Tarihli ve 33434 Sayılı`, mukerrer; `clean_item_title`. Document text extraction uses **windows-1254** encoding for old Turkish HTM.

## Security invariants (don't regress)

`validate_target_url` SSRF allowlist `DEFAULT_ALLOWED_DOMAINS` (`resmigazete.gov.tr`, `www.resmigazete.gov.tr`, `mevzuat.gov.tr`, `www.mevzuat.gov.tr`, subdomains allowed); http/https only; raw IPs rejected; no private/loopback/link-local; ports 80/443 only; every redirect hop revalidated. `MAX_RESPONSE_SIZE`=10MB + `check_response_size`. Keep TLS `verify=True`. Rich output escaped (`rich.markup.escape`). No `.env`/secrets committed. See `SECURITY.md`; report vulns privately, not public issues.

## Tests

`unittest.mock.patch` + `AsyncMock`, hand-built `httpx.Response`, `CliRunner`. Patch `resmi_gazete_cli.scraper.client.ResmiGazeteClient.<method>`. `@pytest.mark.asyncio` used though auto mode; inline sample HTML strings, no fixtures. Add async tests for async code (CONTRIBUTING); TLS `verify=True` must stay; docstrings in Turkish.

## Contributing / release

CONTRIBUTING.md: branch `feat/`/`fix/`, `<type>(<scope>): ...`, types `feat fix docs refactor test chore`. **release-please** drives versioning/CHANGELOG from commits; do not hand-edit `__version__`, `CHANGELOG.md`, or `Formula/resmi-gazete-cli.rb` (auto-updated; `.release-please-manifest.json`, `release-please-config.json`; also syncs `site/index.html`, issue template). CI `.github/workflows/ci.yml`; docs `docs.yml`; release `release-please.yml` -> PyPI + Homebrew `Formula/`. Quality tooling: `.flake8`, `.editorconfig`, `.markdownlint.json`, `.gitattributes` (LF), Python formatting 4-space.
