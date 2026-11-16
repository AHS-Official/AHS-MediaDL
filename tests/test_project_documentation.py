import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTML_IMAGE_SOURCE = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)


def _local_targets(markdown: str):
    targets = [match.group(1).strip() for match in LOCAL_MARKDOWN_LINK.finditer(markdown)]
    targets.extend(match.group(1).strip() for match in HTML_IMAGE_SOURCE.finditer(markdown))
    for target in targets:
        target = target.split("#", 1)[0]
        if not target or target.startswith(("https://", "http://", "mailto:")):
            continue
        yield target


def test_readme_local_references_exist():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    missing = [target for target in _local_targets(readme) if not (PROJECT_ROOT / target).exists()]
    assert not missing, "README references missing local files: " + ", ".join(missing)


def test_architecture_document_matches_existing_project_layers():
    architecture_path = PROJECT_ROOT / "docs" / "ARCHITECTURE.md"
    assert architecture_path.is_file()

    content = architecture_path.read_text(encoding="utf-8")
    expected_directories = (
        "app/",
        "core/",
        "services/",
        "managers/",
        "gui/",
        "utils/",
        "assets/",
        "tests/",
    )
    for directory in expected_directories:
        assert (PROJECT_ROOT / directory).is_dir(), f"Missing project directory: {directory}"
        assert f"`{directory}`" in content, f"Architecture document omits {directory}"

    assert "SearchWorkflowController" in content
    assert "InfoFetcherThread" not in content
    assert "gui/components/cards.py" in content
    assert "gui/components/media_panels.py" in content


def test_gitignore_excludes_development_tool_caches():
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    for entry in (".pytest_cache/", ".mypy_cache/", ".ruff_cache/"):
        assert entry in gitignore
