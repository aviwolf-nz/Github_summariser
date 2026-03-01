from __future__ import annotations

import re
from dataclasses import dataclass


IGNORE_DIRS = {
    ".git/",
    ".venv/",
    "venv/",
    "node_modules/",
    "vendor/",
    "dist/",
    "build/",
    "target/",
    "__pycache__/",
    ".idea/",
    ".vscode/",
    "coverage/",
}

IGNORE_FILE_SUFFIXES = {
    ".lock",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".jar",
    ".min.js",
    ".map",
}

PRIORITY_FILES = {
    "readme.md": 100,
    "readme.rst": 100,
    "pyproject.toml": 95,
    "requirements.txt": 90,
    "package.json": 95,
    "go.mod": 95,
    "cargo.toml": 95,
    "pom.xml": 90,
    "build.gradle": 90,
    "dockerfile": 80,
    ".github/workflows/": 70,
}

ENTRYPOINT_HINTS = ("main", "app", "server", "cli", "index")
MAX_FILE_BYTES = 12_000


@dataclass
class SelectedFile:
    path: str
    score: int
    size: int


def _normalize(path: str) -> str:
    return path.strip().lower()


def is_ignored_path(path: str) -> bool:
    normalized = _normalize(path)
    if any(normalized.startswith(prefix) for prefix in IGNORE_DIRS):
        return True
    return any(normalized.endswith(suffix) for suffix in IGNORE_FILE_SUFFIXES)


def _score_path(path: str) -> int:
    normalized = _normalize(path)
    score = 0

    filename = normalized.split("/")[-1]
    score += PRIORITY_FILES.get(filename, 0)
    for prefix, bonus in PRIORITY_FILES.items():
        if prefix.endswith("/") and normalized.startswith(prefix):
            score += bonus

    if "/docs/" in normalized or normalized.startswith("docs/"):
        score += 40
    if any(hint in filename for hint in ENTRYPOINT_HINTS):
        score += 25
    if normalized.endswith((".py", ".js", ".ts", ".go", ".rs", ".java")):
        score += 20
    if normalized.endswith((".md", ".rst", ".txt")):
        score += 10
    if normalized.count("/") > 5:
        score -= 10

    return score


def select_representative_files(
    tree_entries: list[dict], max_files: int = 20, max_total_size: int = 140_000
) -> list[SelectedFile]:
    candidates: list[SelectedFile] = []
    for entry in tree_entries:
        if entry.get("type") != "blob":
            continue
        path = entry.get("path", "")
        size = int(entry.get("size") or 0)
        if not path or is_ignored_path(path):
            continue
        if size > 300_000:
            continue
        score = _score_path(path)
        if score <= 0:
            continue
        candidates.append(SelectedFile(path=path, score=score, size=size))

    candidates.sort(key=lambda item: (-item.score, item.size, item.path))
    selected: list[SelectedFile] = []
    total_size = 0
    for item in candidates:
        if len(selected) >= max_files:
            break
        if total_size + item.size > max_total_size:
            continue
        selected.append(item)
        total_size += item.size
    return selected


def _truncate(text: str, max_chars: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 3]}..."


def _is_readme_path(path: str) -> bool:
    filename = _normalize(path).split("/")[-1]
    return filename.startswith("readme")


def extract_markdown_insights(text: str) -> str:
    lines = text.splitlines()
    headings: list[str] = []
    paragraphs: list[str] = []

    for line in lines:
        if line.strip().startswith("#"):
            headings.append(line.strip().lstrip("#").strip())

    heading_patterns = ("overview", "about", "architecture", "design", "usage", "getting started")
    for idx, line in enumerate(lines):
        candidate = line.strip().lower()
        if any(pattern in candidate for pattern in heading_patterns):
            block = " ".join(lines[idx + 1 : idx + 5]).strip()
            if block:
                paragraphs.append(block)

    first_paragraph = ""
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith(("#", "-", "*", "```", "<")):
            first_paragraph = stripped
            break

    payload = {
        "headings": headings[:12],
        "first_paragraph": first_paragraph,
        "key_paragraphs": paragraphs[:3],
    }
    return _truncate(str(payload), 1500)


def extract_readme_insights(text: str) -> str:
    lines = text.splitlines()
    headings: list[str] = []
    first_paragraph = ""
    section_matches: list[tuple[str, str]] = []
    section_patterns = (
        "overview",
        "about",
        "architecture",
        "design",
        "structure",
        "installation",
        "setup",
        "usage",
        "getting started",
        "features",
    )

    for idx, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            headings.append(heading)

            heading_low = heading.lower()
            if any(pattern in heading_low for pattern in section_patterns):
                block: list[str] = []
                for tail in lines[idx + 1 :]:
                    stripped = tail.strip()
                    if stripped.startswith("#"):
                        break
                    if stripped and not stripped.startswith(("```", "<")):
                        block.append(stripped)
                    if len(" ".join(block)) > 450:
                        break
                if block:
                    section_matches.append((heading, " ".join(block)))

        if not first_paragraph and line and not line.startswith(("#", "-", "*", "```", "<")):
            first_paragraph = line

    payload = {
        "headings": headings[:20],
        "first_paragraph": _truncate(first_paragraph, 300),
        "key_sections": [
            {"heading": heading, "snippet": _truncate(snippet, 500)}
            for heading, snippet in section_matches[:6]
        ],
    }
    return _truncate(str(payload), 2500)


def extract_source_insights(text: str) -> str:
    imports = re.findall(r"^(?:from\s+\S+\s+import|import\s+\S+).*$", text, flags=re.MULTILINE)
    defs = re.findall(
        r"^(?:def|class|async\s+def|func|interface|type)\s+[A-Za-z0-9_]+.*$",
        text,
        flags=re.MULTILINE,
    )
    docstring_match = re.search(r'"""(.*?)"""', text, flags=re.DOTALL)
    docstring = _truncate(docstring_match.group(1), 400) if docstring_match else ""
    payload = {
        "docstring": docstring,
        "imports": imports[:20],
        "definitions": defs[:30],
    }
    return _truncate(str(payload), 1400)


def extract_manifest_insights(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    picked: list[str] = []
    for line in lines:
        low = line.lower()
        if any(token in low for token in ("dependencies", "require", "scripts", "tool", "framework")):
            picked.append(line)
        if len(picked) >= 30:
            break
    return _truncate("\n".join(picked) or "\n".join(lines[:30]), 1400)


def extract_file_insights(path: str, text: str) -> str:
    lower = path.lower()
    if _is_readme_path(path):
        return extract_readme_insights(text)

    clipped = text[:MAX_FILE_BYTES]
    if lower.endswith((".md", ".rst", ".txt")):
        return extract_markdown_insights(clipped)
    if lower.endswith((".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".xml")):
        return extract_manifest_insights(clipped)
    if lower.endswith(("dockerfile",)):
        return extract_manifest_insights(clipped)
    return extract_source_insights(clipped)


def summarize_tree_shape(tree_entries: list[dict], max_items: int = 30) -> str:
    top_level = sorted({entry.get("path", "").split("/")[0] for entry in tree_entries if entry.get("path")})
    if not top_level:
        return "No files detected in repository tree."
    return ", ".join(top_level[:max_items])
