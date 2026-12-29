"""Path confinement for UI file inputs. No streamlit import (unit-testable)."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
VIDEO_EXTS = {".mp4", ".avi", ".mkv", ".mov"}


def _resolve_input(raw: str, suffixes: set[str] | None = None) -> Path | None:
    """Resolve a user-typed path, confined to the project tree.

    Confinement is by resolve()+is_relative_to(REPO) below (plus a per-callsite
    suffix allowlist); CodeQL's path-injection query does not model the helper,
    hence the targeted suppressions on the two flagged lines.
    """
    if not raw.strip():
        return None
    path = Path(raw.strip())
    if not path.is_absolute():
        path = REPO / path
    path = path.resolve()  # codeql[py/path-injection] confined to REPO by the check below
    if not path.is_relative_to(REPO.resolve()):
        return None
    if suffixes is not None and path.suffix.lower() not in suffixes:
        return None
    return (
        path if path.is_file() else None
    )  # codeql[py/path-injection] see _resolve_input docstring
