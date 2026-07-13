# AdVardiya

**Local-first advertising operations for Meta Ads, powered by the local Codex CLI.**

AdVardiya brings campaign monitoring, deterministic daily analysis, audience
planning, ad-copy drafting, and guarded delivery actions into a single local
workspace. It supports the official Marketing API when credentials are
available and a visible Playwright browser workflow when they are not.

AdVardiya does not require an OpenAI API key. AI-assisted analysis and copy
generation use the Codex CLI already installed and authenticated on the host.

![AdVardiya dashboard](docs/advardiya-dashboard.png)

## Why AdVardiya

Advertising operations often span reporting exports, browser tabs, copy
documents, targeting notes, and manual approval messages. AdVardiya keeps those
steps local and gives every write operation an explicit review boundary.

| Area | Capability |
| --- | --- |
| Performance | Daily spend, impressions, reach, clicks, purchases, CPA, ROAS, CTR, CPC, CPM, and frequency |
| Campaigns | List campaigns, pause or activate delivery, and create campaigns in a paused state |
| Drafts | Persist, edit, validate, delete, and transfer campaign or audience drafts |
| Audiences | Inspect saved audiences and prepare reviewable targeting definitions |
| Creative | Generate three policy-conscious Turkish copy directions through local Codex |
| Browser fallback | Open Ads Manager in a headed Chrome session with a persistent local profile |
| Automation | Use a scoped Codex plugin and `/api/codex/meta/*` endpoints |

## Operating Modes

### Marketing API

With `META_ACCESS_TOKEN` and `META_AD_ACCOUNT_ID` configured, AdVardiya reads
account data through the official Graph API and exposes guarded actions for
campaigns, ad sets, creatives, ads, and saved audiences.

Every spend-affecting action follows the same sequence:

1. Validate and normalize the proposed payload.
2. Return a human-readable preview.
3. Issue an owner-scoped, single-use confirmation token.
4. Execute only after explicit approval.
5. Create new delivery objects as `PAUSED`.

### Playwright Browser

Without Meta credentials, AdVardiya opens Ads Manager in a visible Chrome
window. The user completes login or verification directly with Meta. The
persistent browser profile remains under `.playwright/` on the local machine.

The browser workflow uses visible controls only. It does not collect passwords,
extract cookies or access tokens, replay private GraphQL requests, or inspect
hidden browser storage.

## Architecture

```mermaid
flowchart LR
    UI[AdVardiya Dashboard] --> API[FastAPI Application]
    API --> REPORTS[Deterministic Reporting]
    API --> DRAFTS[Atomic Local Draft Store]
    API --> CODEX[Local Codex CLI]
    API --> GRAPH[Meta Marketing API]
    API --> BROWSER[Headed Playwright Browser]
    CODEX --> PLUGIN[Scoped AdVardiya Plugin]
    PLUGIN --> API
```

- **Dashboard:** responsive operational UI served from `static/ads.html`.
- **Application API:** authenticated FastAPI routes under `/api/meta-ads/*`.
- **Meta service:** configurable Graph API client with bounded fields and action
  validation.
- **Draft store:** owner-isolated atomic JSON persistence under the application
  data directory.
- **Local intelligence:** bounded `codex exec` subprocess integration with no
  OpenAI API key requirement.
- **Browser session:** headed Playwright context with a persistent Chrome
  profile and manual authentication.

## Requirements

| Dependency | Minimum | Used for |
| --- | --- | --- |
| Python | 3.11 | Application and services |
| Node.js | 20 | Playwright MCP integration |
| Google Chrome | Current stable | Visible browser fallback |
| Codex CLI | Current stable | Local analysis and ad-copy generation |

Meta API credentials are optional. Chrome is required only for browser mode,
and Codex is required only for AI-assisted features.

## Quick Start

### Windows PowerShell

```powershell
git clone https://github.com/MuratKomurcu1/advardiya.git
cd advardiya

py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chrome

Copy-Item .env.example .env
python -m uvicorn app:app --host 127.0.0.1 --port 7000
```

### Linux or macOS

```bash
git clone https://github.com/MuratKomurcu1/advardiya.git
cd advardiya

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chrome

cp .env.example .env
python -m uvicorn app:app --host 127.0.0.1 --port 7000
```

Open `http://127.0.0.1:7000`. On first use, configure application
authentication before exposing the service beyond the local machine.

## Configuration

The complete reference is documented in `.env.example`. The advertising
integration uses the following variables:

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `META_ACCESS_TOKEN` | API mode | Empty | Meta access token with the required ad-account permissions |
| `META_AD_ACCOUNT_ID` | API mode | Empty | Numeric account ID, with or without the `act_` prefix |
| `META_GRAPH_VERSION` | No | `v25.0` | Graph API version used by the client |
| `META_TARGET_ROAS` | No | Empty | Optional ROAS threshold for daily observations |
| `META_TARGET_CPA` | No | Empty | Optional CPA threshold for daily observations |
| `ADVARDIYA_DATA_DIR` | No | Platform data directory | Local state and draft storage location |
| `AUTH_ENABLED` | No | `true` | Enables application authentication |
| `LOCALHOST_BYPASS` | No | `false` | Development-only loopback bypass; never enable on a shared host |

Example:

```dotenv
META_ACCESS_TOKEN=
META_AD_ACCOUNT_ID=
META_GRAPH_VERSION=v25.0
META_TARGET_ROAS=2.5
META_TARGET_CPA=300
```

When the token or account ID is empty, select **Connection** and open the
Playwright browser from the dashboard.

## Local Codex Integration

The scoped Codex bundle is located in `integrations/codex`. It provides:

- connection and capability discovery;
- account, campaign, audience, and insight reads;
- deterministic daily reports;
- preview and confirmation endpoints for writes;
- a browser-mode safety contract for visible Ads Manager operations.

AdVardiya invokes the local CLI in ephemeral, read-only Codex sessions. The
dedicated bridge directory contains only bounded prompts and generated output.
See [the Codex integration guide](integrations/codex/README.md) for installation
and token scopes.

## API Overview

Browser-facing administration routes use `/api/meta-ads/*`. Scoped Codex tokens
use `/api/codex/meta/*`.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/meta-ads/status` | Connection and configuration status |
| `GET` | `/api/meta-ads/daily-report` | Daily metrics, comparison, and deterministic observations |
| `GET` | `/api/meta-ads/campaigns` | Campaign inventory |
| `GET` | `/api/meta-ads/audiences` | Saved audience inventory |
| `GET/POST/DELETE` | `/api/meta-ads/drafts/*` | Persistent campaign and audience drafts |
| `POST` | `/api/meta-ads/actions/preview` | Validate an action and issue a confirmation token |
| `POST` | `/api/meta-ads/actions/execute` | Execute one previously confirmed action |
| `POST` | `/api/meta-ads/browser/open` | Open the persistent headed browser |
| `POST` | `/api/meta-ads/codex/ad-copy` | Generate reviewable copy through local Codex |

## Safety and Security

- Keep `AUTH_ENABLED=true` outside an isolated local development session.
- Bind to `127.0.0.1` unless a trusted reverse proxy and TLS are configured.
- Never commit `.env`, Meta tokens, browser profiles, generated data, or API
  tokens. These paths are excluded by `.gitignore`.
- Confirmation tokens expire after five minutes, are single-use, and are bound
  to the requesting owner.
- New campaigns, ad sets, and ads are forced to `PAUSED` by the service layer.
- Generated copy remains a draft and must be reviewed for factual accuracy and
  current advertising-policy compliance.
- A browser UI can change without notice. AdVardiya stops when a target cannot
  be identified confidently rather than guessing at a spend-affecting control.

## Validation

Run the focused advertising and authorization checks:

```powershell
.\.venv\Scripts\python.exe -m pytest `
  tests/test_meta_ads_service.py `
  tests/test_meta_ads_drafts.py `
  tests/test_api_token_routes.py `
  tests/test_api_token_user_route_gate.py `
  tests/test_codex_ssh_host_validation.py `
  tests/test_codex_cookbook_admin_gate.py -q

node --check static/js/meta-ads.js
```

The dashboard is also verified with Playwright at desktop and mobile viewport
sizes, including form validation, draft persistence, edit/delete flows,
horizontal overflow, console errors, and browser-session lifecycle.

## Project Status

AdVardiya is under active development. The Marketing API client and confirmation
model are implemented, but any live account operation still depends on the
permissions, review status, and limits of the connected Meta application and ad
account.

AdVardiya is an independent project and is not affiliated with, endorsed by, or
sponsored by Meta Platforms, Inc. "Meta" and related product names are used only
to describe compatibility.

## License and Attribution

This project is based on Odysseus and remains licensed under the GNU Affero
General Public License v3.0 or later. Original copyright and attribution notices
are preserved in [LICENSE](LICENSE) and
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).

AdVardiya-specific modifications are copyright Murat Komurcu.
