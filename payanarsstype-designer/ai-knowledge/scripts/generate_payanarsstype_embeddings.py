#!/usr/bin/env python3
"""
Build context-enriched PayanarssType documents and SentenceTransformer vectors.

Run from the ai-knowledge project root:
    python scripts/embed_payanarsstype.py

Install:
    pip install sentence-transformers torch

Input:
    data/PayanarssTypeScript.json

Outputs:
    output/PayanarssType_Enriched_Knowledge.jsonl
    output/PayanarssType_Embeddings.jsonl
    output/PayanarssType_Enrichment_Report.json

The output embedding JSONL is compatible with the existing
store_payanarsstype_pinecone.py script:
    chunk_id, document_id, chunk_index, chunk_count, text,
    embedding, embedding_model, token_count, metadata
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sentence_transformers import SentenceTransformer


DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_INPUT = "data/PayanarssTypeScript.json"
DEFAULT_CHUNK_TOKENS = 220
DEFAULT_OVERLAP_TOKENS = 30


def read_source(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as f:
        records = json.load(f)
    if not isinstance(records, list):
        raise ValueError("Source JSON must contain an array of PayanarssType records.")
    return records


def text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value, ensure_ascii=False)


def index_records(records: list[dict[str, Any]]) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    by_id: dict[str, dict] = {}
    duplicates: list[str] = []

    for row in records:
        rid = text_value(row.get("Id"))
        if not rid:
            raise ValueError("A source record has an empty Id.")
        if rid in by_id:
            duplicates.append(rid)
        by_id[rid] = row

    if duplicates:
        raise ValueError(f"Duplicate source Id values: {sorted(set(duplicates))[:20]}")

    children: dict[str, list[dict]] = defaultdict(list)
    for row in records:
        parent_id = text_value(row.get("ParentId"))
        rid = text_value(row.get("Id"))
        # Root convention: Id == ParentId. Do not make a root its own child.
        if parent_id and parent_id != rid:
            children[parent_id].append(row)

    for values in children.values():
        values.sort(key=lambda x: (text_value(x.get("Name")).casefold(), text_value(x.get("Id"))))

    return by_id, children


def resolve_attribute(attribute: Any, by_id: dict[str, dict]) -> tuple[str, str, str]:
    """Support attribute references represented as IDs or embedded objects."""
    if isinstance(attribute, dict):
        aid = text_value(attribute.get("Id") or attribute.get("AttributeId"))
        name = text_value(attribute.get("Name"))
        description = text_value(attribute.get("Description"))
        if aid and aid in by_id:
            source = by_id[aid]
            name = name or text_value(source.get("Name"))
            description = description or text_value(source.get("Description"))
        return aid, name, description

    aid = text_value(attribute)
    source = by_id.get(aid)
    if source:
        return aid, text_value(source.get("Name")), text_value(source.get("Description"))
    return aid, "", ""


def hierarchy_path(record: dict, by_id: dict[str, dict]) -> list[str]:
    """Resolve the path using ParentId only; detect loops and preserve source names."""
    current = record
    visited: set[str] = set()
    names: list[str] = []

    while current:
        rid = text_value(current.get("Id"))
        if not rid or rid in visited:
            break
        visited.add(rid)
        name = text_value(current.get("Name")) or rid
        names.append(name)

        parent_id = text_value(current.get("ParentId"))
        if not parent_id or parent_id == rid:
            break
        current = by_id.get(parent_id)
        if current is None:
            break

    return list(reversed(names))


def describe_record(
    record: dict,
    by_id: dict[str, dict],
    children: dict[str, list[dict]],
) -> tuple[dict, list[str]]:
    rid = text_value(record.get("Id"))
    parent_id = text_value(record.get("ParentId"))
    type_id = text_value(record.get("PayanarssTypeId"))
    name = text_value(record.get("Name")) or rid
    description = text_value(record.get("Description"))

    parent = by_id.get(parent_id) if parent_id and parent_id != rid else None
    type_record = by_id.get(type_id)
    direct_children = children.get(rid, [])

    parent_name = text_value(parent.get("Name")) if parent else ""
    parent_description = text_value(parent.get("Description")) if parent else ""
    type_name = text_value(type_record.get("Name")) if type_record else ""
    type_description = text_value(type_record.get("Description")) if type_record else ""

    attribute_docs = []
    unresolved_attributes = []
    raw_attributes = record.get("Attributes") or []
    if not isinstance(raw_attributes, list):
        raw_attributes = [raw_attributes]

    for item in raw_attributes:
        aid, aname, adesc = resolve_attribute(item, by_id)
        attribute_docs.append({
            "Id": aid,
            "Name": aname,
            "Description": adesc,
        })
        if not aname and not adesc:
            unresolved_attributes.append(aid or text_value(item))

    child_docs = [
        {
            "Id": text_value(child.get("Id")),
            "Name": text_value(child.get("Name")),
            "Description": text_value(child.get("Description")),
        }
        for child in direct_children
    ]

    path = hierarchy_path(record, by_id)
    unresolved = []
    if parent_id and parent_id != rid and parent is None:
        unresolved.append(f"ParentId:{parent_id}")
    if type_id and type_record is None:
        unresolved.append(f"PayanarssTypeId:{type_id}")
    unresolved.extend(f"Attribute:{x}" for x in unresolved_attributes)

    # KnowledgeText is intentionally source-grounded. It explains relationships
    # but does not add rules or semantics absent from the source descriptions.
    parts = [
        f"Knowledge domain: PayanarssType metadata library.",
        f"Record: {name} (Id: {rid}).",
    ]
    if description:
        parts.append(f"Record description: {description}")
    else:
        parts.append("The source record has no description.")

    if parent:
        parts.append(
            f"It is a child of {parent_name} (ParentId: {parent_id}). "
            f"The parent is described as: {parent_description or 'No source description is defined.'}"
        )
    elif parent_id == rid:
        parts.append("This is a root record because its Id and ParentId are identical.")
    elif parent_id:
        parts.append(f"Its parent reference is {parent_id}, but that parent could not be resolved.")
    else:
        parts.append("No ParentId is specified in the source record.")

    if type_record:
        parts.append(
            f"Its assigned PayanarssType definition is {type_name} "
            f"(PayanarssTypeId: {type_id}), defined as: "
            f"{type_description or 'No source description is defined.'}"
        )
    elif type_id:
        parts.append(
            f"Its assigned PayanarssTypeId is {type_id}, but the referenced type definition "
            "could not be resolved."
        )
    else:
        parts.append("No PayanarssTypeId is specified.")

    if attribute_docs:
        attribute_sentences = []
        for attr in attribute_docs:
            label = attr["Name"] or attr["Id"] or "Unidentified attribute"
            detail = attr["Description"] or "No source description is available."
            attribute_sentences.append(f"{label} (Id: {attr['Id'] or 'not supplied'}): {detail}")
        parts.append("Applicable attributes: " + "; ".join(attribute_sentences) + ".")
    else:
        parts.append("No attributes are defined for this record.")

    if child_docs:
        child_sentences = []
        for child in child_docs:
            child_detail = child["Description"] or "No source description is defined."
            child_sentences.append(
                f"{child['Name'] or child['Id']} (Id: {child['Id']}): {child_detail}"
            )
        parts.append(
            f"It has {len(child_docs)} direct child record(s): "
            + " ".join(child_sentences)
        )
    else:
        parts.append("No direct child records are defined in the source dataset.")

    knowledge_text = " ".join(parts)

    enriched = {
        "Id": rid,
        "Name": name,
        "ParentId": parent_id,
        "ParentName": parent_name or None,
        "ParentDescription": parent_description or None,
        "PayanarssTypeId": type_id,
        "PayanarssTypeName": type_name or None,
        "PayanarssTypeDescription": type_description or None,
        "Attributes": attribute_docs,
        "Description": record.get("Description"),
        "Children": child_docs,
        "HierarchyPath": " > ".join(path),
        "KnowledgeText": knowledge_text,
    }
    return enriched, unresolved


def split_by_tokens(
    text: str,
    tokenizer,
    max_tokens: int,
    overlap: int,
) -> list[tuple[str, int]]:
    """Token-aware splitting so SentenceTransformer does not silently truncate."""
    token_ids = tokenizer.encode(text, add_special_tokens=False)
    if not token_ids:
        return []

    chunks = []
    start = 0
    while start < len(token_ids):
        end = min(start + max_tokens, len(token_ids))
        chunk_ids = token_ids[start:end]
        chunk_text = tokenizer.decode(
            chunk_ids, skip_special_tokens=True, clean_up_tokenization_spaces=True
        ).strip()
        if chunk_text:
            chunks.append((chunk_text, len(chunk_ids)))
        if end >= len(token_ids):
            break
        start = max(0, end - overlap)
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--chunk-tokens", type=int, default=DEFAULT_CHUNK_TOKENS)
    parser.add_argument("--overlap-tokens", type=int, default=DEFAULT_OVERLAP_TOKENS)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--output-dir", default="output")
    args = parser.parse_args()

    if args.chunk_tokens <= 0 or args.overlap_tokens < 0:
        raise ValueError("chunk-tokens must be positive and overlap-tokens cannot be negative.")
    if args.overlap_tokens >= args.chunk_tokens:
        raise ValueError("overlap-tokens must be smaller than chunk-tokens.")

    project_root = Path(__file__).resolve().parent.parent
    input_path = (project_root / args.input).resolve()
    output_dir = (project_root / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        raise FileNotFoundError(f"Source JSON not found: {input_path}")

    records = read_source(input_path)
    by_id, children = index_records(records)
    model = SentenceTransformer(args.model)
    tokenizer = model.tokenizer

    enriched_path = output_dir / "PayanarssType_Enriched_Knowledge.jsonl"
    embeddings_path = output_dir / "PayanarssType_Embeddings.jsonl"
    report_path = output_dir / "PayanarssType_Enrichment_Report.json"

    enriched_docs = []
    unresolved = []
    for record in records:
        enriched, missing = describe_record(record, by_id, children)
        enriched_docs.append(enriched)
        for item in missing:
            unresolved.append({"Id": enriched["Id"], "Name": enriched["Name"], "Reference": item})

    # Chunk each complete KnowledgeText only after the entire record context is assembled.
    pending = []
    for doc in enriched_docs:
        chunks = split_by_tokens(
            doc["KnowledgeText"], tokenizer, args.chunk_tokens, args.overlap_tokens
        )
        for chunk_index, (chunk_text, token_count) in enumerate(chunks):
            pending.append({
                "chunk_id": f'{doc["Id"]}::chunk_{chunk_index:03d}',
                "document_id": doc["Id"],
                "chunk_index": chunk_index,
                "chunk_count": len(chunks),
                "text": chunk_text,
                "token_count": token_count,
                "metadata": {
                    "Id": doc["Id"],
                    "ParentId": doc["ParentId"],
                    "Name": doc["Name"],
                    "PayanarssTypeId": doc["PayanarssTypeId"],
                    "ParentName": doc["ParentName"] or "",
                    "PayanarssTypeName": doc["PayanarssTypeName"] or "",
                    "hierarchy_path": doc["HierarchyPath"].split(" > ") if doc["HierarchyPath"] else [],
                    "source_file": input_path.name,
                    "document_type": "PayanarssTypeKnowledge",
                },
            })

    texts = [row["text"] for row in pending]
    vectors = model.encode(
        texts,
        batch_size=args.batch_size,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    with enriched_path.open("w", encoding="utf-8") as f:
        for doc in enriched_docs:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")

    with embeddings_path.open("w", encoding="utf-8") as f:
        for row, vector in zip(pending, vectors):
            output = {
                **row,
                "embedding_model": args.model,
                "embedding": vector.astype(float).tolist(),
            }
            f.write(json.dumps(output, ensure_ascii=False) + "\n")

    source_ids = set(by_id)
    parent_missing = [
        {"Id": r["Id"], "ParentId": text_value(r.get("ParentId"))}
        for r in records
        if text_value(r.get("ParentId"))
        and text_value(r.get("ParentId")) != text_value(r.get("Id"))
        and text_value(r.get("ParentId")) not in source_ids
    ]
    type_missing = [
        {"Id": r["Id"], "PayanarssTypeId": text_value(r.get("PayanarssTypeId"))}
        for r in records
        if text_value(r.get("PayanarssTypeId"))
        and text_value(r.get("PayanarssTypeId")) not in source_ids
    ]
    expected_child_count = sum(len(v) for v in children.values())
    actual_child_count = sum(len(doc["Children"]) for doc in enriched_docs)
    duplicate_document_ids = len(enriched_docs) - len({d["Id"] for d in enriched_docs})

    report = {
        "source_file": input_path.name,
        "source_record_count": len(records),
        "enriched_document_count": len(enriched_docs),
        "unique_document_id_count": len({d["Id"] for d in enriched_docs}),
        "duplicate_document_id_count": duplicate_document_ids,
        "direct_child_relationships_expected": expected_child_count,
        "direct_child_relationships_included": actual_child_count,
        "embedding_vector_count": len(pending),
        "embedding_dimension": int(vectors.shape[1]) if len(vectors) else 0,
        "embedding_model": args.model,
        "chunk_tokens": args.chunk_tokens,
        "overlap_tokens": args.overlap_tokens,
        "parent_references_unresolved": parent_missing,
        "payanarsstype_references_unresolved": type_missing,
        "other_unresolved_references": unresolved,
        "all_source_records_have_one_document": len(records) == len(enriched_docs),
        "all_document_ids_unique": duplicate_document_ids == 0,
        "all_direct_children_included": expected_child_count == actual_child_count,
        "all_relationships_resolved": not parent_missing and not type_missing and not unresolved,
        "outputs": {
            "enriched_knowledge": str(enriched_path.relative_to(project_root)),
            "embeddings": str(embeddings_path.relative_to(project_root)),
        },
    }

    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n=== PayanarssType embedding summary ===")
    print(f"Source records:             {len(records)}")
    print(f"Enriched documents:         {len(enriched_docs)}")
    print(f"Embedding chunks/vectors:   {len(pending)}")
    print(f"Vector dimensions:          {vectors.shape[1] if len(vectors) else 0}")
    print(f"Unresolved parent refs:     {len(parent_missing)}")
    print(f"Unresolved type refs:       {len(type_missing)}")
    print(f"Unresolved other refs:      {len(unresolved)}")
    print(f"Enriched JSONL:             {enriched_path}")
    print(f"Embedding JSONL:            {embeddings_path}")
    print(f"Validation report:          {report_path}")


if __name__ == "__main__":
    main()
