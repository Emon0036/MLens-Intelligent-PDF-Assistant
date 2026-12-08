"""Pack textbook paragraphs and link small discovery chunks to complete evidence."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from math import isfinite

from .embedding_tokens import EMBEDDING_LIMIT, EmbeddingTokens
from .formula_registry import render_formula
from .knowledge_sources import REVIEWED_DESCRIPTIONS, Sources, source_references

PROSE_TARGET = 200
PROSE_MIN = 150
OVERLAP_RANGE = (25, 40)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z“‘])")
GENERAL_TYPES = {"text", "definition", "chapter_summary", "exercise", "numbered_list"}


@dataclass(frozen=True)
class TextUnit:
    content: str
    record: dict
    overlap: bool = False


def unique_refs(references: list[dict]) -> list[dict]:
    by_location = {}
    for ref in references:
        key = (ref["record_id"], ref["pdf_page"], ref.get("table_row"), tuple(ref.get("bbox") or ()))
        by_location.setdefault(key, ref)
    return list(by_location.values())


class ChunkBuilder:
    def __init__(self, tokens: EmbeddingTokens):
        self.tokens = tokens
        self.chunks: list[dict] = []
        self.prose_number = 0

    def add(
        self, identifier: str, kind: str, section: str, label: str, content: str,
        searchable: str, refs: list[dict], *, record_kind: str,
        parent_id: str | None = None, indexable: bool = True, **details,
    ) -> None:
        self.chunks.append({
            "id": identifier,
            "parent_id": parent_id,
            "content": content,
            "searchable_text": searchable,
            "type": kind,
            "record_kind": record_kind,
            "section": section,
            "pdf_page": refs[0]["pdf_page"],
            "label": label,
            "source_refs": refs,
            "bbox": refs[0].get("bbox"),
            "indexable": indexable,
            "content_tokens": self.tokens.count(content),
            "searchable_tokens": self.tokens.count(searchable),
            **details,
        })

    def fit_line(self, line: str, header: str) -> list[str]:
        """Only discovery aliases may be split inside long prose sentences."""
        fragments = []
        for sentence in SENTENCE_BREAK.split(line):
            remaining = sentence.strip()
            while self.tokens.count(f"{header}\n{remaining}") > PROSE_TARGET:
                available = PROSE_TARGET - self.tokens.count(header) - 2
                if available <= 0:
                    raise ValueError("A discovery header exceeds the search budget.")
                offsets = self.tokens.offsets(remaining)
                end = offsets[min(available, len(offsets)) - 1][1]
                while end and self.tokens.count(f"{header}\n{remaining[:end]}") > PROSE_TARGET:
                    end -= 1
                if not end:
                    raise ValueError("Cannot split a discovery alias at the configured token budget.")
                fragments.append(remaining[:end].rstrip())
                remaining = remaining[end:].lstrip()
            if remaining:
                fragments.append(remaining)
        return fragments

    def discovery_groups(self, lines: list[str], header: str) -> list[str]:
        groups = []
        group: list[str] = []
        for line in lines:
            if not line.strip():
                continue
            parts = [line] if self.tokens.count(f"{header}\n{line}") <= PROSE_TARGET else self.fit_line(line, header)
            for part in parts:
                if group and self.tokens.count("\n".join([header, *group, part])) > PROSE_TARGET:
                    groups.append("\n".join(group))
                    group = []
                group.append(part)
        if group:
            groups.append("\n".join(group))
        return groups

    def protected(
        self, identifier: str, kind: str, section: str, label: str, title: str, content: str,
        lines: list[str], refs: list[dict], *, record_kind: str, **details,
    ) -> None:
        header = f"{section}\n{title}"
        searchable = "\n".join([header, *lines])
        full_fits = max(self.tokens.count(content), self.tokens.count(searchable)) <= EMBEDDING_LIMIT
        self.add(
            identifier, kind, section, label, content, searchable if full_fits else header, refs,
            record_kind=record_kind, indexable=full_fits, **details,
        )
        if not full_fits:
            for index, group in enumerate(self.discovery_groups(lines, header), start=1):
                self.add(
                    f"{identifier}-search-{index:02}", kind, section, label, group,
                    f"{header}\n{group}", refs, parent_id=identifier, record_kind="discovery",
                )

    def emit_prose(self, group: list[TextUnit], section: str) -> None:
        if not group or all(unit.overlap for unit in group):
            return
        self.prose_number += 1
        refs = unique_refs([ref for unit in group for ref in source_references(unit.record)])
        content = "\n\n".join(unit.content for unit in group)
        self.add(
            f"chunk-text-{self.prose_number:03}", "text", section, "", content,
            f"{section}\n{content}", refs, record_kind="general_text",
            overlap_tokens=sum(len(self.tokens.offsets(unit.content)) for unit in group if unit.overlap),
            overlap_record_ids=[unit.record["id"] for unit in group if unit.overlap],
        )

    def overlap(self, group: list[TextUnit]) -> TextUnit | None:
        last = group[-1]
        if last.record["content_type"] != "text":
            return None
        sentences = SENTENCE_BREAK.split(last.content)
        for count in range(1, len(sentences) + 1):
            suffix = " ".join(sentences[-count:])
            length = len(self.tokens.offsets(suffix))
            if OVERLAP_RANGE[0] <= length <= OVERLAP_RANGE[1]:
                return TextUnit(suffix, last.record, overlap=True)
            if length > OVERLAP_RANGE[1]:
                return None
        return None

    def pack_prose(self, records: list[dict], section: str) -> None:
        group: list[TextUnit] = []
        for record in records:
            content = record["content"]
            if self.tokens.count(f"{section}\n{content}") > EMBEDDING_LIMIT:
                self.emit_prose(group, section)
                group = []
                self.protected(
                    f"chunk-{record['id']}", "text", section, "", "Complete text record", content,
                    content.splitlines(), source_references(record), record_kind=record["content_type"],
                )
                continue
            combined = "\n\n".join(unit.content for unit in group)
            count = self.tokens.count(f"{section}\n{combined}\n\n{content}")
            current_count = self.tokens.count(f"{section}\n{combined}")
            # A slightly longer chunk is preferable to a very short one if
            # joining one whole paragraph makes a coherent section passage.
            limit = PROSE_TARGET if current_count >= PROSE_MIN else 220
            if group and count > limit:
                self.emit_prose(group, section)
                previous = self.overlap(group)
                group = (
                    [previous] if previous
                    and self.tokens.count(f"{section}\n{previous.content}\n\n{content}") <= PROSE_TARGET
                    else []
                )
            group.append(TextUnit(content, record))
        self.emit_prose(group, section)


def add_prose_and_examples(builder: ChunkBuilder, records: list[dict]) -> None:
    pending: list[dict] = []
    section = ""
    for record in records:
        kind = record["content_type"]
        if record.get("exclude_from_general_text") or kind == "layout_text":
            continue
        if any(item["role"] == "partial" for item in record.get("table_overlaps", [])):
            raise ValueError(f"Review mixed prose and table text in {record['id']} before chunking.")
        if record["section"] != section or kind in {"formula", "worked_example"}:
            builder.pack_prose(pending, section)
            pending = []
            section = record["section"]
        if kind == "worked_example":
            content = record["content"]
            builder.protected(
                f"chunk-{record['id']}", "text", section, "", "Worked example",
                content, content.splitlines(), source_references(record), record_kind=kind,
            )
        elif kind in GENERAL_TYPES:
            pending.append(record)
    builder.pack_prose(pending, section)


def figure_search_lines(description: dict) -> list[str]:
    lines = []
    for key in ("title", "diagram_type"):
        if description.get(key):
            lines.append(description[key])
    lines.extend(description["visible_labels"])
    for axis in description["axes"]:
        prefix = f"{axis['panel']} panel " if axis["panel"] else ""
        unit = f" ({axis['unit']})" if axis["unit"] else ""
        ticks = f"; ticks: {', '.join(axis['tick_labels'])}" if axis["tick_labels"] else ""
        lines.append(f"{prefix}{axis['orientation']} axis: {axis['label'] or 'unlabeled'}{unit}{ticks}")
    for legend in description["legends"]:
        appearance = f" ({legend['appearance']})" if legend["appearance"] else ""
        panel = f"{legend['panel']} panel " if legend["panel"] else ""
        lines.append(f"{panel}Legend: {legend['label']}{appearance}")
    lines.extend(f"{value['label']}: {value['value']}" for value in description["explicit_values"])
    nodes = {node["id"]: node["label"] for node in description["nodes"]}
    lines.extend(nodes.values())
    for edge in description["relationships"]:
        condition = f" ({edge['condition']})" if edge["condition"] else ""
        lines.append(f"{nodes[edge['source']]} → {nodes[edge['target']]}{condition}")
    lines.extend(description["branch_conditions"])
    lines.extend(description["trends_and_comparisons"])
    return list(dict.fromkeys(lines))


def figure_content(figure: dict) -> tuple[str, dict | None]:
    description = figure["description"] if figure["review_status"] in REVIEWED_DESCRIPTIONS else None
    content = figure["caption"]
    if description:
        content += "\n\n" + json.dumps(description, ensure_ascii=False, indent=2)
    return content, description


def build_chunks(sources: Sources, formulas: list[dict], tokenizer: EmbeddingTokens) -> list[dict]:
    builder = ChunkBuilder(tokenizer)
    add_prose_and_examples(builder, sources.text)
    for table in sources.tables:
        builder.protected(
            f"chunk-{table['id']}", "table", table["section"], table["label"], table["caption"],
            table["markdown"], table["searchable_content"].splitlines()[1:], source_references(table),
            record_kind="complete_table",
        )
    for figure in sources.figures:
        content, description = figure_content(figure)
        builder.protected(
            f"chunk-{figure['id']}", "figure", figure["section"], figure["label"], figure["caption"],
            content, figure_search_lines(description) if description else [], source_references(figure),
            record_kind="complete_figure", evidence_scope="reviewed_description" if description else "caption_only",
            image=figure["image"],
        )
    for formula in formulas:
        content = render_formula(formula)
        builder.protected(
            f"chunk-{formula['id']}", "formula", formula["section"], "", formula["title"],
            content, content.splitlines()[1:], formula["source_refs"], record_kind="complete_formula",
            formula_id=formula["id"], worked_example_ids=formula["worked_example_ids"],
        )
    return builder.chunks


def validate_chunks(chunks: list[dict], sources: Sources, formulas: list[dict], tokens: EmbeddingTokens) -> dict:
    by_chunk = {chunk["id"]: chunk for chunk in chunks}
    by_source = sources.by_id
    if len(by_chunk) != len(chunks):
        raise ValueError("Chunk IDs are not unique.")
    children = Counter(chunk["parent_id"] for chunk in chunks if chunk["parent_id"])
    for chunk in chunks:
        if not chunk["content"].strip() or not chunk["searchable_text"].strip() or not chunk["source_refs"]:
            raise ValueError(f"Empty or unanchored chunk: {chunk['id']}.")
        if chunk["type"] not in {"text", "table", "figure", "formula"}:
            raise ValueError(f"Invalid chunk type: {chunk['id']}.")
        if chunk["content_tokens"] != tokens.count(chunk["content"]) or (
            chunk["searchable_tokens"] != tokens.count(chunk["searchable_text"])
        ) or (
            chunk["indexable"] and chunk["searchable_tokens"] > EMBEDDING_LIMIT
        ):
            raise ValueError(f"Wrong token count or truncation risk: {chunk['id']}.")
        primary = chunk["source_refs"][0]
        if any(chunk[key] != primary[key] for key in ("pdf_page", "bbox", "section")):
            raise ValueError(f"Incorrect primary source location: {chunk['id']}.")
        if chunk["label"] != (chunk["source_refs"][0]["label"] if chunk["type"] in {"table", "figure"} else ""):
            raise ValueError(f"Incorrect API label: {chunk['id']}.")
        for ref in chunk["source_refs"]:
            coordinates = ref["bbox"]
            if not 1 <= ref["pdf_page"] <= 48 or (coordinates is not None and (
                len(coordinates) != 4 or not all(isfinite(value) for value in coordinates)
                or coordinates[0] > coordinates[2] or coordinates[1] > coordinates[3]
            )):
                raise ValueError(f"Invalid PDF coordinates: {chunk['id']}.")
            original = by_source[ref["record_id"]]
            if {k: v for k, v in ref.items() if k != "table_row"} not in source_references(original):
                raise ValueError(f"Unverified source locator: {chunk['id']}.")
            if "table_row" in ref and ref["table_row"] not in {
                row["row_number"] for row in original.get("rows", [])
            }:
                raise ValueError(f"Unverified table row: {chunk['id']}.")
        if chunk["record_kind"] == "general_text" and any(
            ref["section"] != chunk["section"] for ref in chunk["source_refs"]
        ):
            raise ValueError(f"Prose chunk crossed a section boundary: {chunk['id']}.")
        if chunk["parent_id"]:
            parent = by_chunk[chunk["parent_id"]]
            if parent["parent_id"] is not None or parent["indexable"] or any(
                parent[key] != chunk[key] for key in ("section", "source_refs", "type", "label")
            ):
                raise ValueError(f"Invalid discovery parent: {chunk['id']}.")
        elif not chunk["indexable"] and chunk["id"] not in children:
            raise ValueError(f"Oversize parent has no searchable child: {chunk['id']}.")
    prose_by_id: dict[str, list[str]] = {}
    for chunk in chunks:
        if not chunk["parent_id"] and chunk["record_kind"] in {"general_text", "definition"}:
            for ref in chunk["source_refs"]:
                prose_by_id.setdefault(ref["record_id"], []).append(chunk["content"])
    definitions = [
        record for record in sources.text
        if record["content_type"] == "definition" and not record.get("exclude_from_general_text")
    ]
    complete = {
        "tables": sum(by_chunk[f"chunk-{table['id']}"]["content"] == table["markdown"] for table in sources.tables),
        "figures": sum(by_chunk[f"chunk-{figure['id']}"]["content"] == figure_content(figure)[0] for figure in sources.figures),
        "worked_examples": sum(
            by_chunk[f"chunk-{record['id']}"]["content"] == record["content"]
            for record in sources.text if record["content_type"] == "worked_example"
        ),
        "definitions": sum(
            any(record["content"] in content for content in prose_by_id.get(record["id"], []))
            for record in definitions
        ),
        "formulas": sum(by_chunk[f"chunk-{formula['id']}"]["content"] == render_formula(formula) for formula in formulas),
    }
    expected = {
        "tables": len(sources.tables), "figures": len(sources.figures),
        "worked_examples": sum(record["content_type"] == "worked_example" for record in sources.text),
        "definitions": len(definitions),
        "formulas": len(formulas),
    }
    if complete != expected:
        raise ValueError(f"Some protected content was not preserved: {complete}.")
    return {
        "status": "passed", "unique_ids": True, "source_locations_match": True,
        "within_embedding_budget": True, "section_boundaries_preserved": True,
        "protected_records": complete, "discovery_links_valid": True,
    }
