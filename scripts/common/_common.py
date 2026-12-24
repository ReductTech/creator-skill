"""Small shared path and metadata helpers for authoring commands."""

from pathlib import Path
import json
import os
import sys
from course_paths import modules_directory, outline_paths

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))


def get_target_root(project=None):
    value = project if project is not None else os.environ.get("CREATOR_SKILL_PROJECT_ROOT")
    if not value:
        raise ValueError("Specify the project directory with --project")
    root = Path(value)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError(f"Project must be an existing absolute directory: {root}")
    return root.resolve()


def __getattr__(name):
    # Existing tools import ROOT; resolve it only for tools that need a project.
    if name == "ROOT":
        return get_target_root()
    raise AttributeError(name)


def require_target_root(requested=None):
    """Legacy root arguments may confirm the configured root, never override it."""
    root = get_target_root()
    if requested is not None and Path(requested).resolve() != root:
        raise ValueError("Target overrides must match the selected project")
    return root


def project_path(value, *, external=False):
    """Anchor relative paths to the selected project, independent of the caller's cwd."""
    root = get_target_root()
    value = Path(value).expanduser()
    target = (value if value.is_absolute() else root / value).resolve()
    if not external and not target.is_relative_to(root):
        raise ValueError(f"Path must stay inside targetRoot: {target}")
    return target


def read_modules(root=None, *, include_live=False):
    root = Path(root) if root is not None else get_target_root()
    paths = outline_paths(root)
    if include_live:
        base = root/'modules' if (root/'modules').is_dir() else root
        paths.extend(sorted(base.glob('*/live.json')))
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(document, dict):
            raise ValueError(f"Invalid outline: {path}")
        yield path.parent, document


def resolve_module(requested, root=None, *, include_live=False):
    matches = [
        (directory, doc)
        for directory, doc in read_modules(root, include_live=include_live)
        if requested.lower()
        in {
            directory.name.lower(),
            str(doc.get("id", directory.name)).lower(),
            str(doc.get("alias", "")).lower(),
            str(doc.get("moduleIdentity", {}).get("id", "")).lower(),
        }
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one module matching {requested!r}; found {len(matches)}"
        )
    return matches[0]


def emit_result(result: dict, *, status: str = "ok") -> None:
    """Write one JSON result, retaining tool-specific fields and status values."""
    payload = {"status": status, **result}
    print(json.dumps(payload, ensure_ascii=False))


def scratchpad_path(
    directory: Path, requested: Path | None = None, *, default: str,
    page_directory: str | None = None,
) -> Path:
    """Resolve an intermediate output inside its module; reject escapes and symlinks out.

    Explicit paths are relative to cwd, matching other tool path arguments.
    This helper validates only; callers create directories after input validation.
    """
    module = directory.resolve()
    if page_directory is not None:
        if not page_directory or Path(page_directory).name != page_directory or page_directory in {".", ".."} or "/" in page_directory or "\\" in page_directory:
            raise ValueError("Page directory must be a single semantic directory name")
        scratchpad = (module / "pages" / page_directory / "_scratchpad").resolve()
    else:
        scratchpad = (module / "_scratchpad").resolve()
    target = project_path(requested) if requested is not None and not requested.is_absolute() else (requested if requested is not None else scratchpad / default).resolve()
    # Explicit page-local outputs are also valid for tools with module-wide defaults.
    if requested is not None and page_directory is None and target.is_relative_to(module):
        parts = target.relative_to(module).parts
        if len(parts) >= 3 and parts[0] == "pages" and parts[2] == "_scratchpad":
            scratchpad = (module / "pages" / parts[1] / "_scratchpad").resolve()
    if not scratchpad.is_relative_to(module) or not target.is_relative_to(scratchpad):
        raise ValueError(
            f"Intermediate output must be inside the module or selected page _scratchpad: {target}"
        )
    return target


def report_error(error: Exception) -> int:
    """Report an execution error on stderr and return the shared exit code 2."""
    message = str(error)
    print(message, file=sys.stderr)
    emit_result({"error": message}, status="error")
    return 2
