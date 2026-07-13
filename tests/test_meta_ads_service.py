from __future__ import annotations

import pytest

from services.meta_ads.service import (
    MetaAdsConfig,
    MetaAdsError,
    MetaAdsService,
    build_observations,
    compare_metrics,
    summarize_insight_rows,
)


def test_config_accepts_account_prefix_and_current_graph_version(monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_123456789")
    monkeypatch.setenv("META_GRAPH_VERSION", "25.0")

    config = MetaAdsConfig.from_env()

    assert config.configured is True
    assert config.account_id == "123456789"
    assert config.graph_version == "v25.0"
    assert config.account_path == "act_123456789"


def test_config_rejects_non_numeric_account(monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_not-safe")

    with pytest.raises(MetaAdsError, match="numeric ad account ID"):
        MetaAdsConfig.from_env()


@pytest.mark.asyncio
async def test_confirmation_is_owner_scoped_and_single_use():
    service = MetaAdsService(MetaAdsConfig("token", "123456789"))
    preview = await service.preview(
        "murat",
        "set_status",
        {"object_type": "campaign", "object_id": "987654321", "status": "paused"},
    )

    action, payload = await service.pending.consume(preview["confirmation_token"], "murat")
    assert action == "set_status"
    assert payload["status"] == "PAUSED"

    with pytest.raises(MetaAdsError, match="invalid or expired"):
        await service.pending.consume(preview["confirmation_token"], "murat")


@pytest.mark.asyncio
async def test_new_campaign_is_always_created_paused():
    service = MetaAdsService(MetaAdsConfig("token", "123456789"))
    preview = await service.preview(
        "murat",
        "create_campaign",
        {
            "name": "Sales test",
            "objective": "OUTCOME_SALES",
            "status": "ACTIVE",
            "special_ad_categories": [],
        },
    )

    assert preview["payload"]["status"] == "PAUSED"


def test_insight_summary_calculates_commerce_metrics():
    rows = [
        {
            "spend": "100",
            "impressions": "2000",
            "reach": "1000",
            "clicks": "40",
            "inline_link_clicks": "30",
            "actions": [{"action_type": "purchase", "value": "4"}],
            "action_values": [{"action_type": "purchase", "value": "360"}],
        }
    ]

    result = summarize_insight_rows(rows)

    assert result["ctr"] == 2.0
    assert result["cpc"] == 2.5
    assert result["cpm"] == 50.0
    assert result["frequency"] == 2.0
    assert result["cpa"] == 25.0
    assert result["roas"] == 3.6


def test_observations_flag_spend_growth_with_purchase_decline():
    current = {"spend": 140, "purchases": 2, "ctr": 1.2, "frequency": 2.1, "roas": 1.4, "cpa": 70}
    previous = {"spend": 100, "purchases": 3}
    config = MetaAdsConfig("token", "123456789", target_roas=2.0, target_cpa=50)

    observations = build_observations(current, previous, config)
    codes = {item["code"] for item in observations}

    assert "roas_below_target" in codes
    assert "cpa_above_target" in codes
    assert "spend_up_purchases_down" in codes
    assert compare_metrics(current, previous)["spend"] == 40.0
