"""Import rules from ADR 0001. Fails CI when a boundary is crossed."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
DOMAIN_FORBIDDEN = (
    "sqlalchemy",
    "fastapi",
    "starlette",
    "httpx",
    "requests",
    "celery",
    "app.coach",
    "app.db",
    "app.modules",
    "app.config",
    "yaml",
)


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def _violations(files: list[Path], forbidden: tuple[str, ...]) -> list[str]:
    return [
        f"{f.relative_to(APP)} imports {name}"
        for f in files
        for name in sorted(_imports(f))
        if any(name == bad or name.startswith(bad + ".") for bad in forbidden)
    ]


def test_domain_is_pure() -> None:
    files = sorted((APP / "domain").rglob("*.py"))
    assert files, "domain package is missing"
    assert _violations(files, DOMAIN_FORBIDDEN) == []


def test_nothing_outside_coach_imports_coach() -> None:
    """Only the coach's own routes (`modules/coach`) may reach into `app/coach`."""
    own = (APP / "coach", APP / "modules" / "coach")
    files = [f for f in APP.rglob("*.py") if not any(d in f.parents for d in own)]
    assert _violations(files, ("app.coach",)) == []


def test_only_the_llm_adapter_imports_a_provider_sdk() -> None:
    files = [f for f in APP.rglob("*.py") if f != APP / "coach" / "llm.py"]
    assert _violations(files, ("anthropic",)) == []
