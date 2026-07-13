"""Authenticated browser-facing routes for Meta advertising operations."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request

from core.middleware import require_admin
from src.auth_helpers import get_current_user
from services.meta_ads import (
    DraftNotFoundError,
    MetaAdsError,
    get_meta_ads_draft_store,
    get_meta_ads_service,
)
from services.meta_ads.browser import get_meta_browser_session
from services.local_codex import LocalCodexError, get_local_codex


def _raise_http(exc: MetaAdsError) -> None:
    detail: dict[str, Any] = {"message": str(exc)}
    if exc.code is not None:
        detail["meta_code"] = exc.code
    raise HTTPException(exc.status_code, detail)


CAMPAIGN_OBJECTIVES = {
    "OUTCOME_SALES",
    "OUTCOME_LEADS",
    "OUTCOME_TRAFFIC",
    "OUTCOME_ENGAGEMENT",
    "OUTCOME_AWARENESS",
    "OUTCOME_APP_PROMOTION",
}
SPECIAL_AD_CATEGORIES = {"CREDIT", "EMPLOYMENT", "HOUSING", "ISSUES_ELECTIONS_POLITICS"}


def _owner(request: Request) -> str:
    return get_current_user(request) or "admin"


def _text(value: Any, field: str, maximum: int = 500) -> str:
    result = str(value or "").strip()
    if not result:
        raise HTTPException(400, f"{field} is required")
    return result[:maximum]


def _normalize_draft(kind: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(400, "payload must be an object")
    if kind == "campaign":
        objective = str(payload.get("objective") or "OUTCOME_SALES").strip().upper()
        if objective not in CAMPAIGN_OBJECTIVES:
            raise HTTPException(400, "unsupported campaign objective")
        categories = payload.get("special_ad_categories") or []
        if not isinstance(categories, list):
            raise HTTPException(400, "special_ad_categories must be an array")
        categories = [str(item).strip().upper() for item in categories if str(item).strip()]
        if any(item not in SPECIAL_AD_CATEGORIES for item in categories):
            raise HTTPException(400, "unsupported special ad category")
        return {
            "name": _text(payload.get("name"), "name", 200),
            "objective": objective,
            "buying_type": "AUCTION",
            "special_ad_categories": categories,
            "notes": str(payload.get("notes") or "").strip()[:3000],
        }
    if kind == "audience":
        targeting = payload.get("targeting")
        if not isinstance(targeting, dict):
            raise HTTPException(400, "targeting must be an object")
        countries = targeting.get("geo_locations", {}).get("countries", [])
        if not isinstance(countries, list) or not countries:
            raise HTTPException(400, "at least one country is required")
        age_min = int(targeting.get("age_min") or 18)
        age_max = int(targeting.get("age_max") or 65)
        if age_min < 18 or age_max > 65 or age_min > age_max:
            raise HTTPException(400, "age range must be between 18 and 65")
        return {
            "name": _text(payload.get("name"), "name", 200),
            "description": str(payload.get("description") or "").strip()[:1000],
            "targeting": targeting,
        }
    raise HTTPException(400, "kind must be campaign or audience")


def _public_draft(draft: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in draft.items() if key != "owner"}


def setup_meta_ads_routes() -> APIRouter:
    router = APIRouter(prefix="/api/meta-ads", tags=["meta_ads"])

    @router.get("/status")
    async def status(request: Request):
        require_admin(request)
        return get_meta_ads_service().configuration()

    @router.get("/drafts")
    async def list_drafts(request: Request, kind: str | None = Query(None)):
        require_admin(request)
        if kind is not None and kind not in {"campaign", "audience"}:
            raise HTTPException(400, "kind must be campaign or audience")
        rows = get_meta_ads_draft_store().list(_owner(request), kind)
        return {"data": [_public_draft(item) for item in rows]}

    @router.post("/drafts/{kind}")
    async def save_draft(request: Request, kind: str, body: dict[str, Any] = Body(default_factory=dict)):
        require_admin(request)
        normalized = _normalize_draft(kind, body.get("payload"))
        draft_id = str(body.get("draft_id") or "").strip() or None
        try:
            draft = get_meta_ads_draft_store().save(_owner(request), kind, normalized, draft_id)
        except DraftNotFoundError:
            raise HTTPException(404, "draft not found")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return _public_draft(draft)

    @router.delete("/drafts/{draft_id}")
    async def delete_draft(request: Request, draft_id: str):
        require_admin(request)
        try:
            get_meta_ads_draft_store().delete(_owner(request), draft_id)
        except DraftNotFoundError:
            raise HTTPException(404, "draft not found")
        return {"ok": True}

    @router.post("/drafts/{draft_id}/transferred")
    async def mark_draft_transferred(
        request: Request,
        draft_id: str,
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        require_admin(request)
        result = body.get("result")
        if not isinstance(result, dict):
            raise HTTPException(400, "result must be an object")
        try:
            draft = get_meta_ads_draft_store().mark_transferred(_owner(request), draft_id, result)
        except DraftNotFoundError:
            raise HTTPException(404, "draft not found")
        return _public_draft(draft)

    @router.post("/browser/open")
    async def open_browser(request: Request):
        require_admin(request)
        config = get_meta_ads_service().config
        try:
            return await get_meta_browser_session().open(config.account_id or None)
        except Exception as exc:
            raise HTTPException(503, f"Browser could not be opened: {exc}")

    @router.get("/browser/status")
    async def browser_status(request: Request):
        require_admin(request)
        return await get_meta_browser_session().status()

    @router.get("/browser/visible")
    async def browser_visible(request: Request, max_length: int = Query(30000, ge=1000, le=100000)):
        require_admin(request)
        try:
            return await get_meta_browser_session().visible_text(max_length)
        except Exception as exc:
            raise HTTPException(409, str(exc))

    @router.post("/browser/close")
    async def close_browser(request: Request):
        require_admin(request)
        return await get_meta_browser_session().close()

    @router.get("/codex/status")
    async def codex_status(request: Request):
        require_admin(request)
        return get_local_codex().status()

    @router.post("/codex/ad-copy")
    async def codex_ad_copy(request: Request, body: dict[str, Any] = Body(default_factory=dict)):
        require_admin(request)
        product = str(body.get("product") or "").strip()
        audience = str(body.get("audience") or "").strip()
        offer = str(body.get("offer") or "").strip()
        tone = str(body.get("tone") or "Doğal, güven veren ve doğrudan").strip()
        facts = str(body.get("verified_facts") or "").strip()
        if not product or not audience:
            raise HTTPException(400, "product and audience are required")
        prompt = f"""You are the local copy desk inside AdVardiya.
Write Turkish advertising copy for review, not automatic publication.

Product or service: {product}
Audience: {audience}
Offer: {offer or 'No verified offer supplied'}
Tone: {tone}
Verified facts supplied by the user: {facts or 'None'}

Produce exactly 3 meaningfully different variants. For each include:
- Angle name
- Primary text
- Headline
- Short description
- Call to action
- Why it may work
- Claims or policy risks that must be verified

Do not invent prices, discounts, deadlines, guarantees, certifications, ingredients,
customer counts, health outcomes, or product capabilities. Do not use sensitive
personal-attribute language. Answer only in Turkish with clear Markdown headings."""
        try:
            result = await get_local_codex().run(prompt)
            return {"content": result, "provider": "local_codex", "publish_state": "draft"}
        except LocalCodexError as exc:
            raise HTTPException(503, str(exc))

    @router.post("/codex/explain-report")
    async def codex_explain_report(request: Request):
        require_admin(request)
        try:
            report = await get_meta_ads_service().daily_report()
            prompt = f"""You are the local analysis desk inside AdVardiya.
Explain this deterministic advertising report in Turkish for an operator.
Separate observed facts, plausible interpretations, data limitations, and next
checks. Do not recommend automatic budget increases or activation. Never claim
causation from a one-day comparison.

REPORT JSON:
{report}
"""
            result = await get_local_codex().run(prompt)
            return {"content": result, "provider": "local_codex", "report": report}
        except MetaAdsError as exc:
            _raise_http(exc)
        except LocalCodexError as exc:
            raise HTTPException(503, str(exc))

    @router.get("/account")
    async def account(request: Request):
        require_admin(request)
        try:
            return await get_meta_ads_service().account()
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.get("/campaigns")
    async def campaigns(request: Request, limit: int = Query(100, ge=1, le=200)):
        require_admin(request)
        try:
            return {"data": await get_meta_ads_service().campaigns(limit=limit)}
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.get("/insights")
    async def insights(
        request: Request,
        level: str = Query("campaign"),
        since: str | None = Query(None),
        until: str | None = Query(None),
        date_preset: str = Query("yesterday"),
        time_increment: int = Query(1, ge=1, le=90),
        limit: int = Query(500, ge=1, le=1000),
    ):
        require_admin(request)
        try:
            rows = await get_meta_ads_service().insights(
                level=level,
                since=since,
                until=until,
                date_preset=date_preset,
                time_increment=time_increment,
                limit=limit,
            )
            return {"data": rows}
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.get("/daily-report")
    async def daily_report(request: Request):
        require_admin(request)
        try:
            return await get_meta_ads_service().daily_report()
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.get("/audiences")
    async def audiences(request: Request, limit: int = Query(100, ge=1, le=200)):
        require_admin(request)
        try:
            return {"data": await get_meta_ads_service().saved_audiences(limit=limit)}
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.post("/actions/preview")
    async def preview_action(request: Request, body: dict[str, Any] = Body(default_factory=dict)):
        require_admin(request)
        owner = get_current_user(request) or "admin"
        try:
            return await get_meta_ads_service().preview(
                owner,
                str(body.get("action") or ""),
                body.get("payload") if isinstance(body.get("payload"), dict) else {},
            )
        except MetaAdsError as exc:
            _raise_http(exc)

    @router.post("/actions/execute")
    async def execute_action(request: Request, body: dict[str, Any] = Body(default_factory=dict)):
        require_admin(request)
        owner = get_current_user(request) or "admin"
        token = str(body.get("confirmation_token") or "").strip()
        if not token:
            raise HTTPException(400, "confirmation_token is required")
        try:
            return await get_meta_ads_service().execute(owner, token)
        except MetaAdsError as exc:
            _raise_http(exc)

    return router
