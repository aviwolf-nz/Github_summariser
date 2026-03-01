from __future__ import annotations

import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from httpx import HTTPError, HTTPStatusError

from github_summariser.github_client import GitHubClient, InvalidGitHubUrl, parse_github_repo_url
from github_summariser.cache import TTLCache
from github_summariser.llm import build_llm_client_from_env
from github_summariser.models import ErrorResponse, RepoSummaryResponse, SummaryRequest
from github_summariser.repo_analyzer import (
    extract_file_insights,
    select_representative_files,
    summarize_tree_shape,
)

app = FastAPI(
    title="GitHub Summariser API",
    description="Accepts a GitHub repository URL and returns a structured summary.",
    version="0.2.0",
)

github_client = GitHubClient()
logger = logging.getLogger("github_summariser")
if not logger.handlers:
    logging.basicConfig(
        level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() in {"1", "true", "yes"}
LLM_CACHE_TTL_SECONDS = int(os.getenv("CACHE_LLM_TTL_SECONDS", "3600"))
llm_summary_cache = TTLCache[RepoSummaryResponse](ttl_seconds=LLM_CACHE_TTL_SECONDS)


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(message=message).model_dump(),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, __: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content=ErrorResponse(message="Invalid request body. Expected field: github_url").model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, __: Exception):
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(message="Internal server error").model_dump(),
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/summarize", response_model=RepoSummaryResponse)
async def summarize_repo(payload: SummaryRequest) -> RepoSummaryResponse:
    try:
        ref = parse_github_repo_url(str(payload.github_url))
    except InvalidGitHubUrl as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        snapshot = await github_client.fetch_repo_snapshot(ref)
    except HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Repository not found or not public.") from exc
        if exc.response.status_code == 403:
            remaining = exc.response.headers.get("x-ratelimit-remaining")
            reset = exc.response.headers.get("x-ratelimit-reset")
            if remaining == "0":
                detail = "GitHub API rate limit reached."
                if reset:
                    detail = f"{detail} Reset epoch: {reset}."
                raise HTTPException(status_code=429, detail=detail) from exc
            raise HTTPException(status_code=403, detail="GitHub API access forbidden.") from exc
        raise HTTPException(status_code=502, detail="GitHub API request failed.") from exc
    except HTTPError as exc:
        raise HTTPException(status_code=502, detail="Network error while contacting GitHub.") from exc

    repo = snapshot["repo"]
    cache_sha = repo.get("pushed_at") or repo.get("updated_at") or "unknown"
    llm_cache_key = f"llm_summary:{ref.full_name}:{cache_sha}"
    if CACHE_ENABLED:
        cached_summary = llm_summary_cache.get(llm_cache_key)
        if cached_summary is not None:
            logger.info("LLM summary cache hit key=%s", llm_cache_key)
            return cached_summary

    tree_entries = snapshot["tree"]
    selected_files = select_representative_files(tree_entries)
    logger.info(
        "Repo=%s selected_files=%d tree_entries=%d",
        ref.full_name,
        len(selected_files),
        len(tree_entries),
    )
    for selected in selected_files:
        logger.info(
            "Selected file path=%s score=%d size=%d",
            selected.path,
            selected.score,
            selected.size,
        )

    snippets: list[str] = []
    for selected in selected_files:
        try:
            content = await github_client.fetch_file_contents(ref, selected.path)
        except HTTPStatusError as exc:
            status = exc.response.status_code
            if status in {403, 429}:
                logger.warning(
                    "Stopping file fetch due to GitHub limit repo=%s path=%s status=%d",
                    ref.full_name,
                    selected.path,
                    status,
                )
                break
            logger.warning(
                "Skipping file due to GitHub HTTP error repo=%s path=%s status=%d",
                ref.full_name,
                selected.path,
                status,
            )
            continue
        except HTTPError:
            logger.warning(
                "Skipping file due to GitHub network error repo=%s path=%s",
                ref.full_name,
                selected.path,
            )
            continue

        if not content:
            logger.info("Skipped file path=%s reason=no-text-content", selected.path)
            continue
        insight = extract_file_insights(selected.path, content)
        logger.info(
            "Snippet file=%s raw_chars=%d insight_chars=%d",
            selected.path,
            len(content),
            len(insight),
        )
        snippets.append(f"[{selected.path}] {insight}")
        if sum(len(item) for item in snippets) > 16_000:
            logger.info("Snippet budget reached at ~16000 chars; stopping file evidence collection")
            break

    repo_header = [
        f"Repository: {ref.full_name}",
        f"Description: {repo.get('description') or 'N/A'}",
        f"Languages: {', '.join(sorted(snapshot['languages'].keys())) or 'N/A'}",
        f"Topics: {', '.join(repo.get('topics') or []) or 'N/A'}",
        f"Default branch: {repo.get('default_branch') or 'N/A'}",
        f"Tree top-level: {summarize_tree_shape(tree_entries)}",
    ]
    if snapshot["readme"]:
        readme_label = "README"
        if snapshot.get("readme_source") == "parent":
            parent_name = (repo.get("parent") or {}).get("full_name") or "parent repository"
            readme_label = f"README (fallback from {parent_name})"
        logger.info("README evidence added source=%s", snapshot.get("readme_source") or "repository")
        snippets.insert(0, f"[{readme_label}] {extract_file_insights('README.md', snapshot['readme'])}")

    llm_input = "\n".join(repo_header + ["", "Evidence snippets:"] + snippets[:20])
    if len(llm_input) > 20_000:
        llm_input = llm_input[:20_000]
        logger.info("Trimmed llm_input to 20000 chars")

    approx_prompt_tokens = max(1, len(llm_input) // 4)
    logger.info(
        "LLM input stats repo=%s chars=%d approx_tokens=%d snippets=%d",
        ref.full_name,
        len(llm_input),
        approx_prompt_tokens,
        len(snippets[:20]),
    )
    if os.getenv("LOG_LLM_PROMPT", "false").lower() in {"1", "true", "yes"}:
        preview_chars = int(os.getenv("LOG_LLM_PROMPT_PREVIEW_CHARS", "20000"))
        logger.info("LLM input preview (first %d chars):\n%s", preview_chars, llm_input[:preview_chars])

    try:
        llm_client = build_llm_client_from_env()
        result = await llm_client.summarize_repo(llm_input)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="LLM provider request failed.") from exc
    except HTTPError as exc:
        raise HTTPException(status_code=502, detail="Network error while contacting LLM provider.") from exc

    response = RepoSummaryResponse(
        summary=result.summary,
        technologies=result.technologies,
        structure=result.structure,
    )
    if CACHE_ENABLED:
        llm_summary_cache.set(llm_cache_key, response)
        logger.info("LLM summary cache set key=%s ttl_seconds=%d", llm_cache_key, LLM_CACHE_TTL_SECONDS)
    return response
