"""Local headed Playwright session for manual Ads Manager authentication."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from core.constants import BASE_DIR


ADS_MANAGER_URL = "https://adsmanager.facebook.com/adsmanager/manage/campaigns"


class MetaBrowserSession:
    """Own one persistent Chrome context used only for the local Meta session."""

    def __init__(self):
        self._playwright: Any = None
        self._context: Any = None
        self._lock = asyncio.Lock()
        self.profile_dir = Path(BASE_DIR) / ".playwright" / "meta-profile"

    async def open(self, account_id: str | None = None) -> dict[str, Any]:
        async with self._lock:
            if self._context is None:
                try:
                    from playwright.async_api import async_playwright
                except ImportError as exc:
                    raise RuntimeError("Playwright is not installed; run pip install -r requirements.txt") from exc
                self.profile_dir.mkdir(parents=True, exist_ok=True)
                self._playwright = await async_playwright().start()
                try:
                    self._context = await self._playwright.chromium.launch_persistent_context(
                        str(self.profile_dir),
                        channel="chrome",
                        headless=False,
                        viewport={"width": 1440, "height": 900},
                        args=["--no-first-run", "--disable-default-apps"],
                    )
                except Exception:
                    await self._playwright.stop()
                    self._playwright = None
                    raise
            page = self._context.pages[0] if self._context.pages else await self._context.new_page()
            url = ADS_MANAGER_URL
            normalized = str(account_id or "").strip().removeprefix("act_")
            if normalized.isdigit():
                url = f"{ADS_MANAGER_URL}?act={normalized}"
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            await page.bring_to_front()
            return await self.status()

    async def status(self) -> dict[str, Any]:
        running = self._context is not None
        current_url = None
        title = None
        if running:
            pages = self._context.pages
            if pages:
                current_url = pages[0].url
                try:
                    title = await pages[0].title()
                except Exception:
                    title = None
        logged_in = bool(
            current_url
            and "facebook.com" in current_url
            and "login" not in current_url
            and "checkpoint" not in current_url
        )
        return {
            "running": running,
            "logged_in_likely": logged_in,
            "url": current_url,
            "title": title,
            "profile_dir": str(self.profile_dir),
            "manual_login_required": running and not logged_in,
        }

    async def visible_text(self, max_length: int = 30_000) -> dict[str, Any]:
        if self._context is None or not self._context.pages:
            raise RuntimeError("Meta browser is not open")
        page = self._context.pages[0]
        text = await page.locator("body").inner_text(timeout=15_000)
        return {
            "url": page.url,
            "title": await page.title(),
            "text": text[: max(1000, min(int(max_length), 100_000))],
            "truncated": len(text) > max_length,
        }

    async def close(self) -> dict[str, Any]:
        async with self._lock:
            if self._context is not None:
                await self._context.close()
                self._context = None
            if self._playwright is not None:
                await self._playwright.stop()
                self._playwright = None
        return {"running": False, "profile_dir": str(self.profile_dir)}


_browser_session = MetaBrowserSession()


def get_meta_browser_session() -> MetaBrowserSession:
    return _browser_session
