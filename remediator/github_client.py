"""Thin GitHub REST client: Dependabot alerts + pull requests."""
from __future__ import annotations

import json
import logging
from typing import Optional

import requests

from .models import Alert

log = logging.getLogger(__name__)


class GitHubClient:
    def __init__(self, token: str, api_url: str = "https://api.github.com"):
        self.api = api_url.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    def _get_paged(self, path: str, params: dict) -> list[dict]:
        url, out = f"{self.api}{path}", []
        params = {**params, "per_page": 100}
        while url:
            r = self.s.get(url, params=params, timeout=30)
            r.raise_for_status()
            out.extend(r.json())
            url = r.links.get("next", {}).get("url")
            params = None  # next link already carries query
        return out

    def dependabot_alerts(self, repo: str, severities: Optional[list[str]] = None,
                          ecosystems: Optional[list[str]] = None) -> list[Alert]:
        params = {"state": "open"}
        if severities:
            params["severity"] = ",".join(severities)
        if ecosystems:
            params["ecosystem"] = ",".join(ecosystems)
        raw = self._get_paged(f"/repos/{repo}/dependabot/alerts", params)
        return [Alert.from_api(a) for a in raw]

    def advisories(self, cve_id: str = "", ghsa_id: str = "") -> list[dict]:
        """Global GitHub Advisory Database lookup (works even if Dependabot is off for the repo)."""
        params = {"cve_id": cve_id} if cve_id else {"ghsa_id": ghsa_id}
        r = self.s.get(f"{self.api}/advisories", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def default_branch(self, repo: str) -> str:
        r = self.s.get(f"{self.api}/repos/{repo}", timeout=30)
        r.raise_for_status()
        return r.json()["default_branch"]

    def open_pr_for_branch(self, repo: str, branch: str) -> Optional[str]:
        owner = repo.split("/")[0]
        r = self.s.get(f"{self.api}/repos/{repo}/pulls",
                       params={"head": f"{owner}:{branch}", "state": "open"}, timeout=30)
        r.raise_for_status()
        prs = r.json()
        return prs[0]["html_url"] if prs else None

    def create_pr(self, repo: str, head: str, base: str, title: str, body: str,
                  labels: Optional[list[str]] = None, draft: bool = False) -> str:
        r = self.s.post(f"{self.api}/repos/{repo}/pulls", timeout=30, data=json.dumps(
            {"title": title, "head": head, "base": base, "body": body, "draft": draft}))
        if r.status_code >= 400:
            raise RuntimeError(f"PR create failed {r.status_code}: {r.text}")
        pr = r.json()
        if labels:
            lr = self.s.post(f"{self.api}/repos/{repo}/issues/{pr['number']}/labels",
                             data=json.dumps({"labels": labels}), timeout=30)
            if lr.status_code >= 400:
                log.warning("Could not add labels: %s", lr.text)
        return pr["html_url"]
