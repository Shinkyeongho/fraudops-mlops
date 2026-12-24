"""Hashes and JSON files."""

import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def short_key(text: str) -> str:
    """A fixed-length, file-system-safe name for an ID that a caller chose."""
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def read_json(path: Path):
    """utf-8-sig also reads files without a byte order mark; some handed-over files have one."""
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path: Path, content) -> None:
    """Replace the file in one step, so a reader or a stopped task never leaves half a file behind."""
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)
