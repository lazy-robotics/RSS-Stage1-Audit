"""Fetch official RSS paper links and pin reproducible, offline program manifests."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen


@dataclass(frozen=True)
class ProgramPaper:
    paper_id: str
    title: str
    url: str
    sha256: str | None = None  # Optional file digest from LoadedDocument.content_sha256.


def program_url(year: int) -> str:
    return f"https://roboticsconference.org/{year}/program/papers/"


class _PaperLinks(HTMLParser):
    def __init__(self, year: int):
        super().__init__()
        self.base = program_url(year)
        self.papers: dict[str, ProgramPaper] = {}
        self.current: tuple[str, str] | None = None
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            url = urljoin(self.base, dict(attrs).get("href") or "")
            match = re.fullmatch(re.escape(self.base) + r"(p?\d+)/?", url)
            self.current = (match[1], url) if match else None
            self.parts.clear()
        elif tag == "br":
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self.current:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current:
            paper_id, url = self.current
            title = " ".join("".join(self.parts).split())
            if title:
                self.papers.setdefault(paper_id, ProgramPaper(paper_id, title, url))
            self.current = None


def parse_program_index(html: str, year: int) -> list[ProgramPaper]:
    parser = _PaperLinks(year)
    parser.feed(html)
    parser.close()
    if not parser.papers:
        raise ValueError(f"No RSS {year} paper links found")
    return list(parser.papers.values())


def fetch_program_index(year: int, timeout: float = 30.0) -> list[ProgramPaper]:
    with urlopen(program_url(year), timeout=timeout) as response:
        return parse_program_index(response.read().decode("utf-8"), year)


def _digest(data: dict) -> str:
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def save_manifest(
    papers: list[ProgramPaper], year: int, path: str | Path = "manifest.json"
) -> str:
    """Return the digest to pin independently of the manifest file."""
    entries = []
    for paper in papers:
        entry = asdict(paper)
        entries.append({**entry, "entry_sha256": _digest(entry)})
    payload = {"year": year, "source_url": program_url(year), "papers": entries}
    pin = _digest(payload)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**payload, "manifest_sha256": pin}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return pin


def load_manifest(
    path: str | Path = "manifest.json", expected_sha256: str | None = None
) -> list[ProgramPaper]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    pin = payload.pop("manifest_sha256", None)
    if _digest(payload) != pin or (expected_sha256 is not None and expected_sha256 != pin):
        raise ValueError("Manifest SHA-256 mismatch")
    papers = []
    for entry in payload["papers"]:
        entry_pin = entry.pop("entry_sha256")
        if _digest(entry) != entry_pin:
            raise ValueError("Paper entry SHA-256 mismatch")
        papers.append(ProgramPaper(**entry))
    return papers
