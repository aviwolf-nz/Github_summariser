from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from github_summariser.cache import TTLCache


class InvalidGitHubUrl(ValueError):
    """Raised when URL is not a valid GitHub repository URL."""


@dataclass
class GitHubRepoRef:
    owner: str
    repo: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


def parse_github_repo_url(repo_url: str) -> GitHubRepoRef:
    parsed = urlparse(repo_url)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise InvalidGitHubUrl("URL must point to github.com")

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) < 2:
        raise InvalidGitHubUrl("URL must include owner and repository name")

    owner, repo = path_parts[0], path_parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        raise InvalidGitHubUrl("Could not parse owner/repo from URL")

    return GitHubRepoRef(owner=owner, repo=repo)


class GitHubClient:
    BASE = "https://api.github.com"

    def __init__(self, timeout: float = 20.0) -> None:
        self._timeout = timeout
        self._cache_enabled = os.getenv("CACHE_ENABLED", "true").lower() in {"1", "true", "yes"}
        self._snapshot_cache = TTLCache[dict](
            ttl_seconds=int(os.getenv("CACHE_GITHUB_TTL_SECONDS", "600"))
        )

    def _default_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_PAT")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def fetch_repo_snapshot(self, ref: GitHubRepoRef) -> dict:
        cache_key = f"repo_snapshot:{ref.full_name}"
        if self._cache_enabled:
            cached = self._snapshot_cache.get(cache_key)
            if cached is not None:
                return cached

        async with httpx.AsyncClient(
            timeout=self._timeout,
            headers=self._default_headers(),
        ) as client:
            repo = await self._get_json(client, f"/repos/{ref.full_name}")
            languages = await self._get_json(client, f"/repos/{ref.full_name}/languages")
            readme = await self._fetch_readme(client, ref)
            readme_source = "repository"
            if not readme and repo.get("fork") and repo.get("parent"):
                parent_full_name = repo["parent"].get("full_name")
                if parent_full_name:
                    readme = await self._fetch_readme_by_full_name(client, parent_full_name)
                    if readme:
                        readme_source = "parent"
            tree = await self._get_json(
                client,
                f"/repos/{ref.full_name}/git/trees/{repo['default_branch']}?recursive=1",
            )
            snapshot = {
                "repo": repo,
                "languages": languages,
                "readme": readme,
                "readme_source": readme_source if readme else None,
                "tree": tree.get("tree", []),
            }
            if self._cache_enabled:
                self._snapshot_cache.set(cache_key, snapshot)
            return snapshot

    async def fetch_file_contents(self, ref: GitHubRepoRef, path: str) -> str | None:
        async with httpx.AsyncClient(
            timeout=self._timeout,
            headers=self._default_headers(),
        ) as client:
            response = await client.get(f"{self.BASE}/repos/{ref.full_name}/contents/{path}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            payload = response.json()

        if payload.get("encoding") == "base64" and payload.get("content"):
            try:
                decoded = base64.b64decode(payload["content"], validate=False)
                return decoded.decode("utf-8", errors="ignore")
            except (ValueError, UnicodeDecodeError):
                return None

        return None

    async def _fetch_readme(
        self, client: httpx.AsyncClient, ref: GitHubRepoRef
    ) -> str | None:
        return await self._fetch_readme_by_full_name(client, ref.full_name)

    async def _fetch_readme_by_full_name(
        self, client: httpx.AsyncClient, full_name: str
    ) -> str | None:
        endpoint = f"/repos/{full_name}/readme"
        url = f"{self.BASE}{endpoint}"
        response = await client.get(
            url,
            headers={"Accept": "application/vnd.github.raw+json"},
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.text

    async def _get_json(self, client: httpx.AsyncClient, endpoint: str):
        response = await client.get(f"{self.BASE}{endpoint}")
        response.raise_for_status()
        return response.json()
