# GitHub Summariser API

Simple Python API service that takes a GitHub repository URL and returns a human-readable summary of:
- what the project does
- technologies used
- top-level project structure

## Tech stack
- Python 3.11+
- FastAPI
- httpx
- pytest (dev/test)

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn github_summariser.main:app --reload
```

Open docs at `http://127.0.0.1:8000/docs`.

## API
`POST /summarize`

Request body:
```json
{
  "repo_url": "https://github.com/tiangolo/fastapi"
}
```

Example response shape:
```json
{
  "repository": "tiangolo/fastapi",
  "summary": "tiangolo/fastapi appears to be ...",
  "what_it_does": "FastAPI framework, high performance...",
  "technologies": ["Python", "GitHub Actions"],
  "structure": [".github/", "docs/", "fastapi/", "README.md"]
}
```

## Notes
- This service uses public GitHub API endpoints.
- If unauthenticated GitHub rate limits are reached, the API returns HTTP 429.
