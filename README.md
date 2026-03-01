# GitHub Summariser API

API service that takes a public GitHub repository URL and returns:
- `summary` (what the project does)
- `technologies` (main stack/tools)
- `structure` (how the project is organized)

## Requirements
- Python 3.10+

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Configure LLM

### Option A: Nebius Token Factory
```bash
export LLM_PROVIDER=nebius
export NEBIUS_API_KEY=your_key_here
export LLM_BASE_URL=https://api.studio.nebius.com/v1
export LLM_MODEL=meta-llama/Meta-Llama-3.1-70B-Instruct
```

### Option B: OpenAI
```bash
export LLM_PROVIDER=openai
export OPENAI_API_KEY=your_key_here
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_MODEL=gpt-4o-mini
```

## Optional GitHub API authentication (recommended)
To reduce rate-limit errors, provide a Personal Access Token (PAT) for GitHub API calls:
```bash
export GITHUB_TOKEN=your_github_pat_here
```
You can also use:
```bash
export GITHUB_PAT=your_github_pat_here
```
Authenticated requests get a much higher GitHub rate limit.
Important: export this in the same shell/session where you start `uvicorn`. If you set or change it later, restart the server process.

## Run server
```bash
uvicorn github_summariser.main:app --host 0.0.0.0 --port 8000
```

### Optional debug logging
To inspect selected files and LLM input stats:
```bash
export LOG_LEVEL=INFO
export LOG_LLM_PROMPT=true
export LOG_LLM_PROMPT_PREVIEW_CHARS=20000
```

### Optional caching
In-memory TTL caching can reduce GitHub and LLM calls:
```bash
export CACHE_ENABLED=true
export CACHE_GITHUB_TTL_SECONDS=600
export CACHE_LLM_TTL_SECONDS=3600
```
Notes:
- Cache is per-process (non-persistent, reset on restart).
- Good for local runs and single-instance deployments.
- For production, use a shared external cache (for example Redis) to support multiple app instances and persistent cache behavior.

## Test endpoint
```bash
curl -X POST http://localhost:8000/summarize \
  -H "Content-Type: application/json" \
  -d '{"github_url":"https://github.com/frankkramer-lab/GERNERMED-pp"}'
```

Example response:
```json
{
  "summary": "Requests is a Python HTTP client library...",
  "technologies": ["Python", "urllib3", "CI/CD"],
  "structure": "The repository is centered around a Python package with tests and docs..."
}
```

Error response shape:
```json
{
  "status": "error",
  "message": "Description of what went wrong"
}
```

## Model choice
Default model is `meta-llama/Meta-Llama-3.1-70B-Instruct` via Nebius. It is cost-effective, strong for code understanding, and supports structured generation for this task.

## Model selection (OpenAI option)
If using the OpenAI ecosystem, recommended default is `gpt-4o-mini`.
Reasoning:
- Strong code/repository understanding for curated project snippets.
- Reliable structured output for strict JSON response format.
- Lower latency and cost than larger models.
- This service uses compact, selected repository evidence, so very large context models are not required.

## Repository analysis strategy
The service uses a budgeted, high-signal extraction pipeline:
1. Fetch repo metadata, language stats, README, and recursive file tree from GitHub API.
   - If the repo is a fork and has no README, use parent-repo README as a single-hop fallback.
2. Score files by usefulness (README/docs, manifests, entrypoints, CI/config) and skip noisy files (binaries, lock files, vendored/generated folders).
3. Extract compact evidence instead of full files:
   - Markdown: headings + key architecture/overview sections + intro paragraph.
   - Source files: imports and top-level function/class signatures.
   - Manifests/config: dependencies/scripts/build-related lines.
4. Cap selected file count and total prompt size before sending context to the LLM.

This keeps the prompt informative even for large or messy repositories with limited LLM context windows.
