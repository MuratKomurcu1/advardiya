---
name: advardiya
description: Use when the user asks Codex to inspect, analyze, create, activate, pause, or improve advertising campaigns, ad sets, ads, creatives, audiences, or ad copy through AdVardiya. Uses the scoped local API when configured and Playwright browser mode otherwise.
---

# AdVardiya

AdVardiya is a local advertising operations workspace. Use its scoped HTTP API
for structured data whenever a Meta Marketing API connection is configured. Use
Playwright MCP with the dedicated local browser profile when no Meta token is
available.

## Configuration

Expect these environment variables for the local bridge:

- `ADVARDIYA_URL`, usually `http://127.0.0.1:7000`
- `ADVARDIYA_API_TOKEN`, created in AdVardiya Settings > Integrations > Codex Agent

The helper also accepts the legacy `ODYSSEUS_URL` and `ODYSSEUS_API_TOKEN`
variables for compatibility.

Start every task by checking capabilities and connection status:

```bash
python integrations/codex/scripts/advardiya_api.py capabilities
python integrations/codex/scripts/advardiya_api.py meta status
```

## Connection Modes

### Marketing API mode

When `meta status` reports `configured: true`, use the scoped API:

- `GET /api/codex/meta/account`
- `GET /api/codex/meta/campaigns`
- `GET /api/codex/meta/insights`
- `GET /api/codex/meta/daily-report`
- `GET /api/codex/meta/audiences`
- `POST /api/codex/meta/actions/preview`
- `POST /api/codex/meta/actions/execute`

### Playwright browser mode

When `configured: false`, use the project Playwright MCP server. It starts Chrome
with `.playwright/meta-profile`, preserving the user's local login between
sessions.

1. Navigate to `https://adsmanager.facebook.com/adsmanager/manage/campaigns`.
2. If a login or verification page appears, stop and ask the user to complete it
   in the visible browser window. Never request or store their password.
3. Read the accessibility snapshot and visible table content.
4. Use visible controls only. Do not extract cookies, access tokens, private
   GraphQL payloads, or hidden browser storage.
5. If the interface changed and the target cannot be identified with confidence,
   stop instead of guessing.

The persistent profile can only be used by one browser process at a time. Do not
start a second Playwright session against the same profile.

## Safety Contract

- Reading campaigns, insights, and audiences is allowed with read scope.
- Creating, activating, pausing, deleting, changing budgets, changing targeting,
  or publishing creative is spend-affecting.
- Before a spend-affecting action, show the exact account, object, current value,
  proposed value, and expected impact.
- Obtain explicit user approval immediately before execution.
- In API mode, call `preview`, show its returned summary, then call `execute` with
  the single-use confirmation token only after approval.
- In browser mode, stop immediately before the final Save, Publish, Confirm, or
  toggle click and ask for approval.
- Never widen targeting, raise a budget, or activate delivery based only on an
  automated recommendation.
- New campaigns, ad sets, and ads must be created paused first.
- Treat a `403` as an intentional scope restriction. Never bypass it.

## Daily Analysis

Prefer the deterministic daily report first:

```bash
python integrations/codex/scripts/advardiya_api.py meta report
```

Then inspect campaign-level rows when the report flags a change:

```bash
python integrations/codex/scripts/advardiya_api.py meta insights campaign yesterday
```

Report spend, impressions, reach, frequency, clicks, CTR, CPC, CPM, purchases,
CPA, purchase value, and ROAS. Separate facts from interpretation. State when
tracking, attribution, or conversion volume is insufficient. Never present a
short-term fluctuation as causal proof.

## Campaign Status

Preview a pause or activation:

```bash
python integrations/codex/scripts/advardiya_api.py meta preview '{"action":"set_status","payload":{"object_type":"campaign","object_id":"123456789","status":"PAUSED"}}'
```

After the user explicitly approves the returned summary:

```bash
python integrations/codex/scripts/advardiya_api.py meta execute CONFIRMATION_TOKEN
```

## Audiences

For a saved audience, produce a reviewable targeting object first. Include
location, age range, placements or device constraints when relevant, inclusions,
and exclusions. Do not infer sensitive personal attributes. Create it only after
the user approves the complete definition.

## Ad Copy

Write copy as a draft before publication. Provide at least three meaningfully
different variants with primary text, headline, description when useful, call to
action, intended audience, angle, and claims or policy risks requiring review.

Do not invent discounts, guarantees, certifications, customer counts, product
ingredients, health outcomes, or urgency. Check the current official advertising
policy before working in regulated or sensitive categories. Keep a clear record
of what came from the user and what was proposed by Codex.

## Browser-Mode Verification

After any approved browser write:

1. Wait for the visible success state.
2. Re-read the affected row or detail panel.
3. Report the final status and object name.
4. If verification fails, say the result is uncertain and do not retry the final
   click automatically.
