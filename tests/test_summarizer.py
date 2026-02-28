from github_summariser.summarizer import (
    build_summary_text,
    infer_structure,
    infer_technologies,
    infer_what_it_does,
)


def test_infer_what_it_does_from_readme():
    repo = {"description": "fallback description"}
    readme = """# My Project

This project provides a tiny API for summarizing GitHub repositories.
"""
    result = infer_what_it_does(repo, readme)
    assert "tiny API" in result


def test_infer_technologies_from_languages_and_files():
    languages = {"Python": 10000}
    root = [
        {"name": "pyproject.toml", "path": "pyproject.toml", "type": "file"},
        {"name": "Dockerfile", "path": "Dockerfile", "type": "file"},
    ]
    result = infer_technologies(languages, root)
    assert "Python" in result
    assert "Docker" in result


def test_infer_structure_dirs_before_files():
    root = [
        {"name": "src", "type": "dir"},
        {"name": "README.md", "type": "file"},
    ]
    result = infer_structure(root)
    assert result == ["src/", "README.md"]


def test_build_summary_text():
    result = build_summary_text(
        "owner/repo",
        "helps people summarize code quickly.",
        ["Python", "FastAPI"],
        ["src/", "README.md"],
    )
    assert "owner/repo" in result
    assert "Python, FastAPI" in result

