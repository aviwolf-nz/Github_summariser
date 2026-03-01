from github_summariser.llm import _parse_json_payload
from github_summariser.repo_analyzer import (
    extract_file_insights,
    select_representative_files,
)


def test_select_representative_files_prioritizes_readme_and_manifest():
    tree = [
        {"path": "README.md", "type": "blob", "size": 800},
        {"path": "pyproject.toml", "type": "blob", "size": 200},
        {"path": "src/app/main.py", "type": "blob", "size": 1500},
        {"path": "node_modules/react/index.js", "type": "blob", "size": 5000},
    ]
    selected = select_representative_files(tree, max_files=3)
    paths = [item.path for item in selected]
    assert "README.md" in paths
    assert "pyproject.toml" in paths
    assert "node_modules/react/index.js" not in paths


def test_extract_markdown_and_source_insights():
    markdown = "# Title\n\n## Architecture\nService is split into api and worker."
    source = '"""Simple app."""\nimport os\n\ndef run():\n    pass\n'
    md_insight = extract_file_insights("README.md", markdown)
    src_insight = extract_file_insights("main.py", source)
    assert "Architecture" in md_insight
    assert "run" in src_insight


def test_extract_readme_insights_finds_late_architecture_section():
    long_prefix = "intro\n" * 4000
    readme = f"{long_prefix}\n## Architecture\nThis system uses API and worker components."
    insight = extract_file_insights("README.md", readme)
    assert "Architecture" in insight
    assert "worker components" in insight


def test_parse_json_payload_with_fence():
    payload = """```json
{"summary":"x","technologies":["Python"],"structure":"y"}
```"""
    parsed = _parse_json_payload(payload)
    assert parsed["summary"] == "x"
