from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

import httpx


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

    def __init__(self, timeout: float = 15.0) -> None:
        self._timeout = timeout

    async def fetch_repo_details(self, ref: GitHubRepoRef) -> dict:
        async with httpx.AsyncClient(
            timeout=self._timeout,
            headers={"Accept": "application/vnd.github+json"},
        ) as client:
            repo = await self._get_json(client, f"/repos/{ref.full_name}")
            languages = await self._get_json(client, f"/repos/{ref.full_name}/languages")
            root = await self._get_json(client, f"/repos/{ref.full_name}/contents")
            readme = await self._fetch_readme(client, ref)
            return {
                "repo": repo,
                "languages": languages,
                "root": root,
                "readme": readme,
            }

    async def _fetch_readme(
        self, client: httpx.AsyncClient, ref: GitHubRepoRef
    ) -> str | None:
        endpoint = f"/repos/{ref.full_name}/readme"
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

