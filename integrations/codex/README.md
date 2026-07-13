# AdVardiya Codex Integration

This plugin gives Codex a scoped interface to AdVardiya's campaign reporting,
audience, daily analysis, and confirmed action endpoints.

## Install from the Dashboard

1. Open `/workspace`, then Settings > Integrations.
2. Add an **AdVardiya Codex** integration.
3. Enable `meta_ads:read` and, when needed, `meta_ads:write`.
4. Run the generated installation command in the local terminal.

The generated API token is shown only once. It controls access to AdVardiya,
not access to OpenAI or Meta.

## Environment

```powershell
$env:ADVARDIYA_URL = "http://127.0.0.1:7000"
$env:ADVARDIYA_API_TOKEN = "your_generated_token"
python integrations/codex/scripts/advardiya_api.py capabilities
python integrations/codex/scripts/advardiya_api.py meta status
```

```bash
export ADVARDIYA_URL=http://127.0.0.1:7000
export ADVARDIYA_API_TOKEN=your_generated_token
python3 integrations/codex/scripts/advardiya_api.py capabilities
python3 integrations/codex/scripts/advardiya_api.py meta status
```

## Browser Fallback

The project `.codex/config.toml` registers Microsoft Playwright MCP with a
persistent Chrome profile at `.playwright/meta-profile`. With no Meta token,
Codex follows `skills/advardiya/SKILL.md`: open the visible browser, wait for
manual sign-in, inspect Ads Manager, and request confirmation immediately before
any action that can change delivery or spend.

Do not run the dashboard-owned Playwright browser and Codex Playwright MCP at the
same time because both use the same persistent profile. Close one before opening
the other.

Codex must use the scoped `/api/codex/*` endpoints for application data. Direct
database access and extraction of browser cookies, private GraphQL traffic, or
session tokens are outside the integration contract.
