"""Read the knowledge base and its local evidence cards."""

import json
from collections.abc import Iterator
from pathlib import Path

from crt_ep.application.ports.knowledge import RecipeFile

# area -> (relative root, file suffixes)
AREAS = {
    "ClassicUI": ("code/Frontend/ClassicUI", (".js",)),
    "FreedomUI": ("code/Frontend/FreedomUI", (".js",)),
    "RemoteModule": ("code/Frontend/RemoteModule", (".ts",)),
    "Mobile": ("code/Frontend/Mobile", (".ts",)),
    "Backend": ("code/Backend/C#", (".cs",)),
    "SQL": ("code/Backend/SQL", (".sql",)),
    # clio CLI: one SKILL.md per functional block plus a generated reference per command.
    "Clio": ("no-code", (".md",)),
}


def _in_project_folder(path: Path, base: Path) -> bool:
    """A folder holding package.json is a copyable project template, not recipes."""
    for parent in path.parents:
        if parent == base:
            return False
        if (parent / "package.json").is_file():
            return True
    return False


def _fingerprint(root: Path) -> tuple[int, float]:
    """Cheap staleness check: file count plus the newest mtime."""
    count = 0
    newest = 0.0
    for sub in ("code", "no-code"):
        base = root / sub
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in (".js", ".ts", ".cs", ".sql", ".md"):
                count += 1
                newest = max(newest, path.stat().st_mtime)
    return count, newest


def default_root() -> Path:
    return Path(__file__).resolve().parents[4] / "creatio-knowledge-base"


class Folder:
    GUIDES = {"csharp": "CREATIO_CODE_STYLE.md", "frontend": "CREATIO_FRONTEND_CODE_STYLE.md"}

    def __init__(self, root: Path):
        self.root = root.resolve()

    def place(self) -> str:
        return str(self.root)

    def version(self) -> tuple[int, float]:
        return _fingerprint(self.root)

    def files(self) -> Iterator[RecipeFile]:
        for area, (rel_root, suffixes) in AREAS.items():
            base = self.root / rel_root
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if not path.is_file() or path.suffix not in suffixes:
                    continue
                if _in_project_folder(path, base):
                    continue
                rel = path.relative_to(self.root).as_posix()
                try:
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as error:
                    yield RecipeFile(area, rel_root, rel, None, str(error))
                else:
                    yield RecipeFile(area, rel_root, rel, text)

    def guide(self, name: str) -> str | None:
        """Unlike the old reader, refuse external guide names that resolve outside the root."""
        path = self.root / self.GUIDES.get(name.strip().lower(), name)
        if path.resolve().is_relative_to(self.root) and path.is_file():
            return path.read_text(encoding="utf-8")
        return None

    def records(self) -> list[dict]:
        ledger = self.root / "no-code/reference/facts.jsonl"
        return [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]

    def evidence_path(self, card: str) -> str | None:
        story, task = card.split("-")
        tasks = self.root.parent / "dev/tasks"
        for folder in (tasks, tasks / "done"):
            path = next(iter(sorted(folder.glob(f"{story}-*/{task}-*.md"))), None)
            if path is not None:
                return path.relative_to(self.root.parent).as_posix()
        return None

    def evidence_text(self, path: str) -> str:
        return (self.root.parent / path).read_text(encoding="utf-8-sig")
