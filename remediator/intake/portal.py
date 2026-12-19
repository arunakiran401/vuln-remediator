"""Playwright adapter for the central vulnerability reporting portal.

No credentials are stored: `login()` opens a visible browser for the developer to sign in
(SSO / MFA). The browser profile is persisted and reused headlessly by `export()`.
Navigation is described in remediator.yaml `portal.export_steps`, so each team adapts it
without code changes. Placeholders: {repo} {repo_name} {owner} {portal_key}
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urljoin

log = logging.getLogger(__name__)


class PortalError(RuntimeError):
    pass


class SessionExpired(PortalError):
    pass


class PortalClient:
    def __init__(self, cfg: dict, on_log: Optional[Callable[[str], None]] = None):
        self.cfg = cfg
        self.on_log = on_log or (lambda m: log.info(m))
        self.session_dir = Path(cfg["session_dir"]).expanduser()

    def _url(self, u: str) -> str:
        return u if u.startswith("http") else urljoin(self.cfg["base_url"].rstrip("/") + "/", u.lstrip("/"))

    def _context(self, p, headless: bool):
        self.session_dir.mkdir(parents=True, exist_ok=True)
        kw = {"headless": headless, "accept_downloads": True, "viewport": {"width": 1400, "height": 900}}
        ch = self.cfg.get("browser_channel") or "chromium"
        if ch != "chromium":
            kw["channel"] = ch
        return p.chromium.launch_persistent_context(str(self.session_dir), **kw)

    def _logged_in(self, page) -> bool:
        sel = self.cfg.get("logged_in_selector")
        if not sel:
            return True
        try:
            page.wait_for_selector(sel, timeout=8000)
            return True
        except Exception:
            return False

    # ---- human sign-in (visible browser) ----
    def login(self, timeout_s: int = 300) -> bool:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = self._context(p, headless=False)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(self._url(self.cfg.get("login_url") or "/"))
            self.on_log("Browser opened — sign in to the portal (SSO / MFA). Waiting...")
            deadline = time.time() + timeout_s
            sel = self.cfg.get("logged_in_selector")
            ok = False
            while time.time() < deadline:
                try:
                    if sel and page.locator(sel).count() > 0:
                        ok = True
                        break
                except Exception:
                    pass
                if not sel and page.is_closed():
                    ok = True
                    break
                time.sleep(1)
            ctx.close()
            self.on_log("Portal session saved" if ok else "Timed out waiting for sign-in")
            return ok

    def status(self) -> bool:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = self._context(p, headless=True)
            page = ctx.new_page()
            page.goto(self._url(self.cfg.get("login_url") or "/"))
            ok = self._logged_in(page)
            ctx.close()
            return ok

    # ---- headless export ----
    def export(self, repo: str, portal_key: str, dest_dir: Path) -> Path:
        from playwright.sync_api import sync_playwright
        steps = self.cfg.get("export_steps") or []
        if not steps:
            raise PortalError("portal.export_steps is empty in remediator.yaml")
        owner, _, name = repo.partition("/")
        ctx_vars = {"repo": repo, "repo_name": name or repo, "owner": owner, "portal_key": portal_key or name}
        sub = lambda s: s.format(**ctx_vars) if isinstance(s, str) else s  # noqa: E731
        dest_dir.mkdir(parents=True, exist_ok=True)
        timeout = int(self.cfg.get("download_timeout_ms", 60000))

        with sync_playwright() as p:
            ctx = self._context(p, headless=True)
            page = ctx.new_page()
            page.set_default_timeout(30000)
            try:
                page.goto(self._url(self.cfg.get("login_url") or "/"))
                if not self._logged_in(page):
                    raise SessionExpired("Portal session missing or expired — sign in again")
                saved: Optional[Path] = None
                for i, step in enumerate(steps, 1):
                    (kind, arg), = step.items()
                    self.on_log(f"Portal step {i}/{len(steps)}: {kind}")
                    if kind == "goto":
                        page.goto(self._url(sub(arg)))
                    elif kind == "fill":
                        page.fill(sub(arg["selector"]), sub(arg["value"]))
                    elif kind == "press":
                        page.press(sub(arg["selector"]), arg.get("key", "Enter"))
                    elif kind == "click":
                        page.click(sub(arg if isinstance(arg, str) else arg["selector"]))
                    elif kind == "select":
                        page.select_option(sub(arg["selector"]), sub(arg["value"]))
                    elif kind == "wait_for":
                        page.wait_for_selector(sub(arg if isinstance(arg, str) else arg["selector"]))
                    elif kind == "wait_ms":
                        page.wait_for_timeout(int(arg))
                    elif kind == "download":
                        with page.expect_download(timeout=timeout) as dl:
                            page.click(sub(arg if isinstance(arg, str) else arg["click"]))
                        d = dl.value
                        saved = dest_dir / (d.suggested_filename or f"{name}-vulns.xlsx")
                        d.save_as(str(saved))
                    else:
                        raise PortalError(f"Unknown step type '{kind}'")
                if not saved:
                    raise PortalError("export_steps finished without a `download` step")
                self.on_log(f"Downloaded {saved.name}")
                return saved
            except SessionExpired:
                raise
            except Exception as e:
                shot = dest_dir / "portal-error.png"
                try:
                    page.screenshot(path=str(shot))
                except Exception:
                    pass
                raise PortalError(f"{e} (screenshot: {shot})") from e
            finally:
                ctx.close()
