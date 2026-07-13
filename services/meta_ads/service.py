"""Meta Marketing API access and guarded advertising operations."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx


GRAPH_VERSION_RE = re.compile(r"^v\d{1,2}\.\d+$")
OBJECT_ID_RE = re.compile(r"^\d{5,30}$")
ALLOWED_LEVELS = {"account", "campaign", "adset", "ad"}
ALLOWED_STATUSES = {"ACTIVE", "PAUSED"}
ALLOWED_ACTIONS = {
    "set_status",
    "create_campaign",
    "create_adset",
    "create_creative",
    "create_ad",
    "create_saved_audience",
}


class MetaAdsError(RuntimeError):
    """Normalized Meta API or validation error safe to return to local clients."""

    def __init__(self, message: str, *, status_code: int = 400, code: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class MetaAdsConfig:
    access_token: str
    account_id: str
    graph_version: str = "v25.0"
    base_url: str = "https://graph.facebook.com"
    target_roas: float | None = None
    target_cpa: float | None = None

    @classmethod
    def from_env(cls) -> "MetaAdsConfig":
        token = os.getenv("META_ACCESS_TOKEN", "").strip()
        account_id = os.getenv("META_AD_ACCOUNT_ID", "").strip().removeprefix("act_")
        graph_version = os.getenv("META_GRAPH_VERSION", "v25.0").strip()
        if graph_version and not graph_version.startswith("v"):
            graph_version = f"v{graph_version}"
        if graph_version and not GRAPH_VERSION_RE.fullmatch(graph_version):
            raise MetaAdsError("META_GRAPH_VERSION must look like v25.0")
        if account_id and not OBJECT_ID_RE.fullmatch(account_id):
            raise MetaAdsError("META_AD_ACCOUNT_ID must contain only the numeric ad account ID")
        return cls(
            access_token=token,
            account_id=account_id,
            graph_version=graph_version or "v25.0",
            base_url=os.getenv("META_GRAPH_BASE_URL", "https://graph.facebook.com").rstrip("/"),
            target_roas=_optional_float("META_TARGET_ROAS"),
            target_cpa=_optional_float("META_TARGET_CPA"),
        )

    @property
    def configured(self) -> bool:
        return bool(self.access_token and self.account_id)

    @property
    def account_path(self) -> str:
        return f"act_{self.account_id}"


def _optional_float(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise MetaAdsError(f"{name} must be numeric") from exc
    return value if value > 0 else None


def _require_id(value: Any, field: str) -> str:
    result = str(value or "").strip()
    if not OBJECT_ID_RE.fullmatch(result):
        raise MetaAdsError(f"{field} must be a numeric Meta object ID")
    return result


def _required_text(value: Any, field: str, max_length: int = 255) -> str:
    result = str(value or "").strip()
    if not result:
        raise MetaAdsError(f"{field} is required")
    if len(result) > max_length:
        raise MetaAdsError(f"{field} must be at most {max_length} characters")
    return result


def _json_field(value: Any, field: str) -> dict[str, Any] | list[Any]:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise MetaAdsError(f"{field} must be valid JSON") from exc
        if isinstance(parsed, (dict, list)):
            return parsed
    raise MetaAdsError(f"{field} must be an object or array")


class PendingActionStore:
    """Short-lived, single-use confirmations for spend-affecting operations."""

    def __init__(self, ttl_seconds: int = 300):
        self.ttl_seconds = ttl_seconds
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def issue(self, owner: str, action: str, payload: dict[str, Any]) -> tuple[str, int]:
        token = secrets.token_urlsafe(24)
        now = int(time.time())
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        async with self._lock:
            self._purge(now)
            self._items[token] = {
                "owner": owner,
                "action": action,
                "payload": payload,
                "payload_digest": digest,
                "expires_at": now + self.ttl_seconds,
            }
        return token, now + self.ttl_seconds

    async def consume(self, token: str, owner: str) -> tuple[str, dict[str, Any]]:
        now = int(time.time())
        async with self._lock:
            self._purge(now)
            item = self._items.pop(token, None)
        if not item or item["owner"] != owner:
            raise MetaAdsError("Confirmation token is invalid or expired", status_code=409)
        return str(item["action"]), dict(item["payload"])

    def _purge(self, now: int) -> None:
        expired = [key for key, item in self._items.items() if int(item["expires_at"]) <= now]
        for key in expired:
            self._items.pop(key, None)


class MetaAdsService:
    """Async Meta API client with domain validation and confirmation gates."""

    INSIGHT_FIELDS = [
        "account_currency",
        "campaign_id",
        "campaign_name",
        "adset_id",
        "adset_name",
        "ad_id",
        "ad_name",
        "spend",
        "impressions",
        "reach",
        "frequency",
        "clicks",
        "inline_link_clicks",
        "ctr",
        "cpc",
        "cpm",
        "actions",
        "action_values",
        "cost_per_action_type",
    ]

    def __init__(self, config: MetaAdsConfig | None = None):
        self.config = config or MetaAdsConfig.from_env()
        self.pending = PendingActionStore()

    def configuration(self) -> dict[str, Any]:
        return {
            "configured": self.config.configured,
            "account_id": f"act_{self.config.account_id}" if self.config.account_id else None,
            "graph_version": self.config.graph_version,
            "target_roas": self.config.target_roas,
            "target_cpa": self.config.target_cpa,
            "required_environment": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"],
        }

    def _require_configured(self) -> None:
        if not self.config.access_token:
            raise MetaAdsError("META_ACCESS_TOKEN is not configured", status_code=503)
        if not self.config.account_id:
            raise MetaAdsError("META_AD_ACCOUNT_ID is not configured", status_code=503)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_configured()
        query = {"access_token": self.config.access_token, **(params or {})}
        body = _encode_graph_payload(data or {}) if data is not None else None
        url = f"{self.config.base_url}/{self.config.graph_version}/{path.lstrip('/')}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.request(method, url, params=query, data=body)
        except httpx.RequestError as exc:
            raise MetaAdsError("Meta Graph API could not be reached", status_code=502) from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise MetaAdsError("Meta Graph API returned an invalid response", status_code=502) from exc
        if response.is_error or (isinstance(payload, dict) and payload.get("error")):
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            message = str(error.get("error_user_msg") or error.get("message") or "Meta API request failed")
            raise MetaAdsError(
                message,
                status_code=502 if response.status_code >= 500 else 400,
                code=error.get("code"),
            )
        if not isinstance(payload, dict):
            raise MetaAdsError("Meta Graph API returned an unexpected payload", status_code=502)
        return payload

    async def account(self) -> dict[str, Any]:
        return await self._request(
            "GET",
            self.config.account_path,
            params={
                "fields": "id,name,account_status,currency,timezone_name,timezone_offset_hours_utc,amount_spent,balance,spend_cap,business_name",
            },
        )

    async def campaigns(self, limit: int = 100) -> list[dict[str, Any]]:
        payload = await self._request(
            "GET",
            f"{self.config.account_path}/campaigns",
            params={
                "fields": "id,name,status,effective_status,objective,buying_type,daily_budget,lifetime_budget,budget_remaining,created_time,updated_time",
                "limit": max(1, min(int(limit), 200)),
            },
        )
        return list(payload.get("data") or [])

    async def insights(
        self,
        *,
        level: str = "campaign",
        since: str | None = None,
        until: str | None = None,
        date_preset: str = "yesterday",
        time_increment: int = 1,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        if level not in ALLOWED_LEVELS:
            raise MetaAdsError(f"level must be one of: {', '.join(sorted(ALLOWED_LEVELS))}")
        params: dict[str, Any] = {
            "fields": ",".join(self.INSIGHT_FIELDS),
            "level": level,
            "time_increment": max(1, min(int(time_increment), 90)),
            "limit": max(1, min(int(limit), 1000)),
        }
        if since or until:
            if not since or not until:
                raise MetaAdsError("since and until must be supplied together")
            _validate_iso_date(since, "since")
            _validate_iso_date(until, "until")
            params["time_range"] = json.dumps({"since": since, "until": until})
        else:
            params["date_preset"] = date_preset
        payload = await self._request("GET", f"{self.config.account_path}/insights", params=params)
        return list(payload.get("data") or [])

    async def saved_audiences(self, limit: int = 100) -> list[dict[str, Any]]:
        payload = await self._request(
            "GET",
            f"{self.config.account_path}/saved_audiences",
            params={
                "fields": "id,name,description,targeting,time_created,time_updated,approximate_count_lower_bound,approximate_count_upper_bound",
                "limit": max(1, min(int(limit), 200)),
            },
        )
        return list(payload.get("data") or [])

    async def preview(self, owner: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        normalized = self._validate_action(action, payload)
        token, expires_at = await self.pending.issue(owner, action, normalized)
        return {
            "requires_confirmation": True,
            "confirmation_token": token,
            "expires_at": expires_at,
            "action": action,
            "summary": _action_summary(action, normalized),
            "payload": _redact_preview(normalized),
        }

    async def execute(self, owner: str, confirmation_token: str) -> dict[str, Any]:
        action, payload = await self.pending.consume(confirmation_token, owner)
        result = await self._execute_action(action, payload)
        return {"ok": True, "action": action, "result": result}

    def _validate_action(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        action = str(action or "").strip().lower()
        if action not in ALLOWED_ACTIONS:
            raise MetaAdsError(f"Unsupported action: {action}")
        if not isinstance(payload, dict):
            raise MetaAdsError("payload must be an object")

        if action == "set_status":
            object_type = str(payload.get("object_type") or "").strip().lower()
            if object_type not in {"campaign", "adset", "ad"}:
                raise MetaAdsError("object_type must be campaign, adset, or ad")
            status = str(payload.get("status") or "").strip().upper()
            if status not in ALLOWED_STATUSES:
                raise MetaAdsError("status must be ACTIVE or PAUSED")
            return {
                "object_type": object_type,
                "object_id": _require_id(payload.get("object_id"), "object_id"),
                "status": status,
            }

        if action == "create_campaign":
            categories = payload.get("special_ad_categories", [])
            if not isinstance(categories, list):
                raise MetaAdsError("special_ad_categories must be an array")
            return {
                "name": _required_text(payload.get("name"), "name"),
                "objective": _required_text(payload.get("objective") or "OUTCOME_SALES", "objective", 80),
                "buying_type": _required_text(payload.get("buying_type") or "AUCTION", "buying_type", 40),
                "special_ad_categories": [str(item).strip().upper() for item in categories],
                "status": "PAUSED",
            }

        if action == "create_saved_audience":
            targeting = _json_field(payload.get("targeting"), "targeting")
            if not isinstance(targeting, dict):
                raise MetaAdsError("targeting must be an object")
            return {
                "name": _required_text(payload.get("name"), "name"),
                "description": str(payload.get("description") or "").strip()[:1000],
                "targeting": targeting,
            }

        if action == "create_adset":
            targeting = _json_field(payload.get("targeting"), "targeting")
            if not isinstance(targeting, dict):
                raise MetaAdsError("targeting must be an object")
            daily_budget = int(payload.get("daily_budget") or 0)
            if daily_budget <= 0:
                raise MetaAdsError("daily_budget must be a positive integer in the account's minor currency unit")
            result: dict[str, Any] = {
                "name": _required_text(payload.get("name"), "name"),
                "campaign_id": _require_id(payload.get("campaign_id"), "campaign_id"),
                "daily_budget": daily_budget,
                "billing_event": _required_text(payload.get("billing_event") or "IMPRESSIONS", "billing_event", 50),
                "optimization_goal": _required_text(payload.get("optimization_goal") or "OFFSITE_CONVERSIONS", "optimization_goal", 80),
                "bid_strategy": _required_text(payload.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP", "bid_strategy", 80),
                "targeting": targeting,
                "status": "PAUSED",
            }
            if payload.get("promoted_object") is not None:
                promoted = _json_field(payload.get("promoted_object"), "promoted_object")
                if not isinstance(promoted, dict):
                    raise MetaAdsError("promoted_object must be an object")
                result["promoted_object"] = promoted
            for key in ("start_time", "end_time"):
                if payload.get(key):
                    result[key] = _required_text(payload[key], key, 80)
            return result

        if action == "create_creative":
            return {
                "name": _required_text(payload.get("name"), "name"),
                "page_id": _require_id(payload.get("page_id"), "page_id"),
                "link": _required_text(payload.get("link"), "link", 2000),
                "message": _required_text(payload.get("message"), "message", 5000),
                "headline": _required_text(payload.get("headline"), "headline", 255),
                "description": str(payload.get("description") or "").strip()[:1000],
                "call_to_action": _required_text(payload.get("call_to_action") or "SHOP_NOW", "call_to_action", 80),
                "image_hash": _required_text(payload.get("image_hash"), "image_hash", 255),
            }

        if action == "create_ad":
            return {
                "name": _required_text(payload.get("name"), "name"),
                "adset_id": _require_id(payload.get("adset_id"), "adset_id"),
                "creative_id": _require_id(payload.get("creative_id"), "creative_id"),
                "status": "PAUSED",
            }

        raise MetaAdsError(f"Unsupported action: {action}")

    async def _execute_action(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action == "set_status":
            return await self._request("POST", payload["object_id"], data={"status": payload["status"]})
        if action == "create_campaign":
            return await self._request("POST", f"{self.config.account_path}/campaigns", data=payload)
        if action == "create_saved_audience":
            return await self._request("POST", f"{self.config.account_path}/saved_audiences", data=payload)
        if action == "create_adset":
            return await self._request("POST", f"{self.config.account_path}/adsets", data=payload)
        if action == "create_creative":
            object_story_spec = {
                "page_id": payload["page_id"],
                "link_data": {
                    "link": payload["link"],
                    "message": payload["message"],
                    "name": payload["headline"],
                    "description": payload["description"],
                    "image_hash": payload["image_hash"],
                    "call_to_action": {"type": payload["call_to_action"]},
                },
            }
            return await self._request(
                "POST",
                f"{self.config.account_path}/adcreatives",
                data={"name": payload["name"], "object_story_spec": object_story_spec},
            )
        if action == "create_ad":
            return await self._request(
                "POST",
                f"{self.config.account_path}/ads",
                data={
                    "name": payload["name"],
                    "adset_id": payload["adset_id"],
                    "creative": {"creative_id": payload["creative_id"]},
                    "status": "PAUSED",
                },
            )
        raise MetaAdsError(f"Unsupported action: {action}")

    async def daily_report(self) -> dict[str, Any]:
        account = await self.account()
        timezone_name = str(account.get("timezone_name") or "UTC")
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            timezone = ZoneInfo("UTC")
        today = datetime.now(timezone).date()
        yesterday = today - timedelta(days=1)
        previous = today - timedelta(days=2)
        rows = await self.insights(
            level="account",
            since=previous.isoformat(),
            until=yesterday.isoformat(),
            time_increment=1,
        )
        by_date = {str(row.get("date_start")): summarize_insight_rows([row]) for row in rows}
        current = by_date.get(yesterday.isoformat(), empty_metrics())
        baseline = by_date.get(previous.isoformat(), empty_metrics())
        return {
            "account": {
                "id": account.get("id"),
                "name": account.get("name"),
                "currency": account.get("currency"),
                "timezone": timezone_name,
            },
            "date": yesterday.isoformat(),
            "comparison_date": previous.isoformat(),
            "metrics": current,
            "comparison": compare_metrics(current, baseline),
            "observations": build_observations(current, baseline, self.config),
            "disclaimer": "Automated observations are decision support, not a guarantee of advertising results.",
        }


def _encode_graph_payload(payload: dict[str, Any]) -> dict[str, Any]:
    encoded: dict[str, Any] = {}
    for key, value in payload.items():
        encoded[key] = json.dumps(value, separators=(",", ":")) if isinstance(value, (dict, list)) else value
    return encoded


def _validate_iso_date(value: str, field: str) -> None:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise MetaAdsError(f"{field} must use YYYY-MM-DD") from exc


def _action_summary(action: str, payload: dict[str, Any]) -> str:
    if action == "set_status":
        verb = "activate" if payload["status"] == "ACTIVE" else "pause"
        return f"{verb} {payload['object_type']} {payload['object_id']}"
    if action == "create_campaign":
        return f"create paused campaign: {payload['name']}"
    if action == "create_adset":
        return f"create paused ad set: {payload['name']} with daily budget {payload['daily_budget']}"
    if action == "create_creative":
        return f"create ad creative: {payload['name']}"
    if action == "create_ad":
        return f"create paused ad: {payload['name']}"
    if action == "create_saved_audience":
        return f"create saved audience: {payload['name']}"
    return action


def _redact_preview(payload: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(payload))


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _action_value(rows: list[dict[str, Any]], keys: set[str], field: str = "actions") -> float:
    total = 0.0
    for row in rows:
        for item in row.get(field) or []:
            if str(item.get("action_type")) in keys:
                total += _number(item.get("value"))
    return total


def empty_metrics() -> dict[str, Any]:
    return {
        "spend": 0.0,
        "impressions": 0,
        "reach": 0,
        "clicks": 0,
        "link_clicks": 0,
        "purchases": 0.0,
        "purchase_value": 0.0,
        "ctr": 0.0,
        "cpc": 0.0,
        "cpm": 0.0,
        "frequency": 0.0,
        "cpa": None,
        "roas": None,
    }


def summarize_insight_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return empty_metrics()
    spend = sum(_number(row.get("spend")) for row in rows)
    impressions = int(sum(_number(row.get("impressions")) for row in rows))
    reach = int(sum(_number(row.get("reach")) for row in rows))
    clicks = int(sum(_number(row.get("clicks")) for row in rows))
    link_clicks = int(sum(_number(row.get("inline_link_clicks")) for row in rows))
    purchase_keys = {"purchase", "omni_purchase", "offsite_conversion.fb_pixel_purchase"}
    purchases = _action_value(rows, purchase_keys)
    purchase_value = _action_value(rows, purchase_keys, "action_values")
    return {
        "spend": round(spend, 2),
        "impressions": impressions,
        "reach": reach,
        "clicks": clicks,
        "link_clicks": link_clicks,
        "purchases": round(purchases, 2),
        "purchase_value": round(purchase_value, 2),
        "ctr": round((clicks / impressions * 100) if impressions else 0, 3),
        "cpc": round((spend / clicks) if clicks else 0, 2),
        "cpm": round((spend / impressions * 1000) if impressions else 0, 2),
        "frequency": round((impressions / reach) if reach else 0, 3),
        "cpa": round(spend / purchases, 2) if purchases else None,
        "roas": round(purchase_value / spend, 3) if spend else None,
    }


def compare_metrics(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    comparison: dict[str, Any] = {}
    for key in ("spend", "impressions", "reach", "clicks", "purchases", "purchase_value", "ctr", "cpc", "cpm", "frequency", "cpa", "roas"):
        current_value = current.get(key)
        previous_value = previous.get(key)
        if current_value is None or previous_value in (None, 0):
            comparison[key] = None
        else:
            comparison[key] = round((_number(current_value) - _number(previous_value)) / abs(_number(previous_value)) * 100, 2)
    return comparison


def build_observations(
    current: dict[str, Any], previous: dict[str, Any], config: MetaAdsConfig
) -> list[dict[str, str]]:
    observations: list[dict[str, str]] = []
    spend = _number(current.get("spend"))
    if spend == 0:
        observations.append({"severity": "info", "code": "no_spend", "message": "Dün reklam harcaması kaydedilmedi."})
        return observations
    if _number(current.get("ctr")) < 0.8:
        observations.append({"severity": "warning", "code": "low_ctr", "message": "CTR %0,8'in altında; kreatif, teklif ve hedef kitle uyumunu inceleyin."})
    if _number(current.get("frequency")) > 3:
        observations.append({"severity": "warning", "code": "high_frequency", "message": "Frekans 3'ün üzerinde; kreatif yorgunluğu ve hedef kitle doygunluğunu kontrol edin."})
    roas = current.get("roas")
    if config.target_roas and roas is not None and _number(roas) < config.target_roas:
        observations.append({"severity": "critical", "code": "roas_below_target", "message": f"ROAS {roas}, tanımlı {config.target_roas} hedefinin altında."})
    cpa = current.get("cpa")
    if config.target_cpa and cpa is not None and _number(cpa) > config.target_cpa:
        observations.append({"severity": "critical", "code": "cpa_above_target", "message": f"CPA {cpa}, tanımlı {config.target_cpa} hedefinin üzerinde."})
    if _number(previous.get("spend")) > 0:
        spend_change = (spend - _number(previous.get("spend"))) / _number(previous.get("spend"))
        purchase_change = _number(current.get("purchases")) - _number(previous.get("purchases"))
        if spend_change > 0.25 and purchase_change < 0:
            observations.append({"severity": "critical", "code": "spend_up_purchases_down", "message": "Harcama %25'ten fazla artarken satın alma sayısı düştü; kampanya kırılımını inceleyin."})
    if not observations:
        observations.append({"severity": "ok", "code": "stable", "message": "Otomatik eşiklerde belirgin bir risk sinyali bulunmadı."})
    return observations


_service: MetaAdsService | None = None


def get_meta_ads_service(*, refresh: bool = False) -> MetaAdsService:
    global _service
    if refresh or _service is None:
        _service = MetaAdsService()
    return _service
