from fastapi import FastAPI, HTTPException
from httpx import HTTPError, HTTPStatusError

from github_summariser.github_client import GitHubClient, InvalidGitHubUrl, parse_github_repo_url
from github_summariser.models import RepoSummaryResponse, SummaryRequest
from github_summariser.summarizer import (
    build_summary_text,
    infer_structure,
    infer_technologies,
    infer_what_it_does,
)

app = FastAPI(
    title="GitHub Summariser API",
    description="Accepts a GitHub repo URL and returns a human-readable summary.",
    version="0.1.0",
)

client = GitHubClient()


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/summarize", response_model=RepoSummaryResponse)
async def summarize_repo(payload: SummaryRequest) -> RepoSummaryResponse:
    try:
        ref = parse_github_repo_url(str(payload.repo_url))
    except InvalidGitHubUrl as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        data = await client.fetch_repo_details(ref)
    except HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Repository not found.") from exc
        if exc.response.status_code == 403:
            raise HTTPException(
                status_code=429,
                detail="GitHub API rate limit reached. Try again later.",
            ) from exc
        raise HTTPException(status_code=502, detail="GitHub API request failed.") from exc
    except HTTPError as exc:
        raise HTTPException(status_code=502, detail="Network error contacting GitHub.") from exc

    repo = data["repo"]
    what_it_does = infer_what_it_does(repo, data["readme"])
    technologies = infer_technologies(data["languages"], data["root"])
    structure = infer_structure(data["root"])
    summary = build_summary_text(ref.full_name, what_it_does, technologies, structure)

    return RepoSummaryResponse(
        repository=ref.full_name,
        summary=summary,
        what_it_does=what_it_does,
        technologies=technologies,
        structure=structure,
    )

