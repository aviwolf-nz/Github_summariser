from __future__ import annotations

import re
from collections.abc import Iterable


TECH_HINTS: dict[str, str] = {
    "requirements.txt": "Python",
    "pyproject.toml": "Python",
    "package.json": "Node.js",
    "tsconfig.json": "TypeScript",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Java",
    "build.gradle": "Java/Kotlin",
    "Gemfile": "Ruby",
    "composer.json": "PHP",
    "Dockerfile": "Docker",
    ".github/workflows": "GitHub Actions",
    "terraform": "Terraform",
}


def _clean_text(text: str) -> str:
    text = re.sub(r"#+\s*", "", text)
    text = re.sub(r"`+", "", text)
    text = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def infer_what_it_does(repo: dict, readme: str | None) -> str:
    if readme:
        lines = [line.strip() for line in readme.splitlines() if line.strip()]
        for line in lines:
            if not line.startswith(("#", "!", "<")):
                cleaned = _clean_text(line)
                if len(cleaned) > 30:
                    return cleaned[:320]

    description = (repo.get("description") or "").strip()
    if description:
        return description

    return "No explicit description found in the README or repository metadata."


def infer_technologies(languages: dict, root_entries: Iterable[dict]) -> list[str]:
    technologies: set[str] = set(languages.keys())

    for entry in root_entries:
        name = (entry.get("name") or "").lower()
        path = (entry.get("path") or "").lower()
        for hint, tech in TECH_HINTS.items():
            if hint in {name, path}:
                technologies.add(tech)
        if name.endswith(".tf"):
            technologies.add("Terraform")
        if name.endswith(".py"):
            technologies.add("Python")
        if name.endswith(".ts"):
            technologies.add("TypeScript")
        if name.endswith(".js"):
            technologies.add("JavaScript")

    return sorted(technologies)


def infer_structure(root_entries: Iterable[dict], max_items: int = 15) -> list[str]:
    dirs = []
    files = []

    for entry in root_entries:
        name = entry.get("name", "")
        if entry.get("type") == "dir":
            dirs.append(f"{name}/")
        else:
            files.append(name)

    dirs.sort()
    files.sort()
    return (dirs + files)[:max_items]


def build_summary_text(
    repo_full_name: str, what_it_does: str, technologies: list[str], structure: list[str]
) -> str:
    tech_text = ", ".join(technologies) if technologies else "Not clearly detected"
    structure_text = ", ".join(structure) if structure else "No top-level files listed"
    return (
        f"{repo_full_name} appears to be a project that {what_it_does} "
        f"It likely uses: {tech_text}. Top-level structure includes: {structure_text}."
    )

