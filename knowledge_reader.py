"""Offline ingestion of local STEM books and notes."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pypdf import PdfReader

from brain_engine import SpatialBrain


STEM_TERMS = {
    "algebra", "algorithm", "angle", "area", "axiom", "calculus", "chemistry",
    "coefficient", "combinatorics", "conjecture", "constant", "derivative",
    "energy", "equation", "force", "function", "geometry", "graph", "integer",
    "integral", "logic", "matrix", "molecule", "number", "operator", "physics",
    "polynomial", "prime", "probability", "proof", "ratio", "real", "set",
    "sequence", "series", "theorem", "variable", "vector",
}
WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,30}")
DEFINITION_PATTERN = re.compile(
    r"\b(?:definition of\s+)?([A-Za-z][A-Za-z0-9_-]{1,30})"
    r"\s+(?:is|means|denotes|is defined as)\s+([^.;\n]{8,180})",
    re.IGNORECASE,
)
FORMULA_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:[A-Za-z0-9()]+(?:\s*[*^/+\-=]\s*[A-Za-z0-9()]+)+)"
)
SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf"}


def _read_book(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return path.read_text(encoding="utf-8", errors="replace")


def _sentence_terms(sentence: str) -> set[str]:
    words = {word.lower() for word in WORD_PATTERN.findall(sentence)}
    terms = words & STEM_TERMS
    heading = re.match(r"^\s*#{1,6}\s+(.+)", sentence)
    if heading:
        terms.update(
            word.lower()
            for word in WORD_PATTERN.findall(heading.group(1))
            if word.lower() in STEM_TERMS
        )
    return terms


def ingest_books(
    brain: SpatialBrain, books_dir: str | Path = "books"
) -> list[dict[str, object]]:
    """Read changed local books, extracting concepts and directed relationships."""
    root = Path(books_dir)
    root.mkdir(parents=True, exist_ok=True)
    outcomes: list[dict[str, object]] = []
    for path in sorted(
        candidate
        for candidate in root.rglob("*")
        if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_EXTENSIONS
    ):
        text = _read_book(path)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        relative = path.resolve().relative_to(root.resolve()).as_posix()
        if brain.ingested_files.get(relative) == digest:
            outcomes.append({"file": relative, "status": "unchanged"})
            continue

        source = f"{relative}@{digest}"
        node_ids: dict[str, str] = {}
        sentence_count = 0
        heading_context: set[str] = set()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            sentence = sentence.strip()
            if not sentence:
                continue
            sentence_count += 1
            heading = re.match(r"^\s*#{1,6}\s+", sentence)
            if heading:
                heading_context = _sentence_terms(sentence)
            terms = _sentence_terms(sentence)
            terms.update(heading_context)
            definitions = {
                match.group(1).lower(): match.group(2).strip()
                for match in DEFINITION_PATTERN.finditer(sentence)
            }
            terms.update(definitions)
            formula_matches = [
                match.group(0).strip()
                for match in FORMULA_PATTERN.finditer(sentence)
                if any(character in match.group(0) for character in "+-*/^=")
                and len(match.group(0)) <= 100
            ]
            related_ids: list[str] = []
            for term in sorted(terms):
                node_ids[term] = brain.add_knowledge_node(
                    term.title(),
                    confidence=0.78 if term in definitions else 0.62,
                    source=source,
                    definition=definitions.get(term),
                )
                related_ids.append(node_ids[term])
            for formula in formula_matches:
                normalized = re.sub(r"\s+", " ", formula)
                formula_id = brain.add_knowledge_node(
                    f"Formula: {normalized}",
                    confidence=0.66,
                    source=source,
                    related_to=related_ids,
                )
                related_ids.append(formula_id)

            if len(related_ids) > 1:
                for source_id in related_ids:
                    for target_id in related_ids:
                        if source_id != target_id:
                            brain.reinforce_synapse(
                                source_id, target_id, confidence=0.62, weight=0.08
                            )

            if re.search(
                r"\b(?:therefore|thus)\b|^\s*(?:theorem|proposition|lemma|corollary)"
                r"(?:\s+[\w.-]+)?\s*:",
                sentence,
                re.I,
            ):
                theorem_text = re.sub(r"\s+", " ", sentence)[:140]
                theorem_id = brain.add_knowledge_node(
                    f"Theorem: {theorem_text}",
                    "Theorem",
                    confidence=0.68,
                    source=source,
                    related_to=related_ids,
                )
                for prerequisite_id in related_ids:
                    if prerequisite_id != theorem_id:
                        brain.reinforce_synapse(
                            prerequisite_id,
                            theorem_id,
                            confidence=0.68,
                            weight=0.12,
                            verified=False,
                        )

        brain.ingested_files[relative] = digest
        outcomes.append({
            "file": relative,
            "status": "ingested",
            "sentences": sentence_count,
            "concepts": len(node_ids),
        })
    return outcomes
