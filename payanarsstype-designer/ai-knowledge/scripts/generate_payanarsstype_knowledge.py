#!/usr/bin/env python3
"""Generate machine-readable, hierarchy-aware knowledge documents from PayanarssType JSON.

Usage:
  python generate_payanarsstype_knowledge.py \
      --input PayanarssTypeScript(3).json \
      --output PayanarssType_Knowledge.jsonl

Each JSONL line is one source record plus a retrieval-friendly text document.
Original IDs and source fields are preserved; no IDs or business rules are invented.
"""

import argparse
import json
from collections import defaultdict, Counter
from pathlib import Path

REQUIRED_FIELDS = {
    "Id", "ParentId", "Name", "PayanarssTypeId", "Attributes", "Description"
}


def clean(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser()

    # Automatically identify the ai-knowledge project directory
    SCRIPT_DIR = Path(__file__).resolve().parent

    BASE_DIR = (
        SCRIPT_DIR.parent
        if SCRIPT_DIR.name.lower() == "scripts"
        else SCRIPT_DIR
    )

    parser.add_argument(
        "--input",
        default=str(BASE_DIR / "data" / "PayanarssTypeScript.json"),
        help="Path to source PayanarssType JSON"
    )

    parser.add_argument(
        "--output",
        default=str(BASE_DIR / "output" / "PayanarssType_Knowledge.jsonl"),
        help="Path to output knowledge JSONL"
    )

    args = parser.parse_args()

    source_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not source_path.is_file():
        raise FileNotFoundError(f"Input JSON file not found: {source_path}")

    print(f"Input file : {source_path}")
    print(f"Output file: {output_path}")

    # Ensure output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Validate input file
    if not source_path.is_file():
        raise FileNotFoundError(f"Input JSON file not found: {source_path}")

    print(f"Input file : {source_path}")
    print(f"Output file: {output_path}")

    records = json.loads(source_path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("Expected the source JSON root to be an array of records.")

    ids = [clean(r.get("Id")) for r in records]
    if any(not x for x in ids):
        raise ValueError("At least one record has a missing/blank Id.")
    duplicates = [k for k, n in Counter(ids).items() if n > 1]
    if duplicates:
        raise ValueError(f"Duplicate Id values found: {duplicates[:10]}")

    by_id = {clean(r["Id"]): r for r in records}
    children = defaultdict(list)
    roots = []
    unresolved_parents = []
    unresolved_types = []

    for record in records:
        rid = clean(record.get("Id"))
        parent_id = clean(record.get("ParentId"))
        type_id = clean(record.get("PayanarssTypeId"))
        if rid == parent_id:
            roots.append(record)
        elif parent_id in by_id:
            children[parent_id].append(record)
        else:
            unresolved_parents.append((rid, parent_id))
        if type_id and type_id not in by_id:
            unresolved_types.append((rid, type_id))

    def get_path(record):
        """Return root-to-record ancestry; stop safely on malformed cycles."""
        path = []
        seen = set()
        current = record
        while current:
            rid = clean(current.get("Id"))
            if rid in seen:
                path.append(f"[cycle detected at {rid}]")
                break
            seen.add(rid)
            path.append(clean(current.get("Name")) or "[unnamed]")
            parent_id = clean(current.get("ParentId"))
            if parent_id == rid:
                break
            current = by_id.get(parent_id)
        return list(reversed(path))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as out:
        for record in records:
            rid = clean(record.get("Id"))
            parent_id = clean(record.get("ParentId"))
            type_id = clean(record.get("PayanarssTypeId"))
            parent = by_id.get(parent_id) if parent_id != rid else None
            type_record = by_id.get(type_id)
            child_records = children.get(rid, [])
            path = get_path(record)

            attributes = record.get("Attributes", [])
            if isinstance(attributes, list):
                attributes_text = json.dumps(attributes, ensure_ascii=False)
            else:
                attributes_text = clean(attributes)

            # Text is deliberately explicit and source-grounded for embedding.
            sections = [
                "Knowledge domain: PayanarssType metadata library",
                f"Record name: {clean(record.get('Name'))}",
                f"Record ID: {rid}",
                f"Parent ID: {parent_id}",
                f"PayanarssType ID: {type_id}",
                "Hierarchy path: " + " > ".join(path),
            ]
            if parent:
                sections.append(
                    f"Parent record: {clean(parent.get('Name'))} (ID: {parent_id})"
                )
            elif parent_id == rid:
                sections.append("Parent relationship: this record is a root record (Id equals ParentId).")
            if type_record:
                sections.append(
                    f"PayanarssType classification record: {clean(type_record.get('Name'))} "
                    f"(ID: {type_id})"
                )
            sections.extend([
                "Description: " + (clean(record.get("Description")) or "[No description supplied in source]"),
                "Attributes (source value): " + (attributes_text if attributes_text else "[]"),
            ])
            if child_records:
                child_lines = [
                    f"- {clean(c.get('Name'))} (ID: {clean(c.get('Id'))}; PayanarssTypeId: {clean(c.get('PayanarssTypeId'))})"
                    for c in child_records
                ]
                sections.append("Direct child records:\n" + "\n".join(child_lines))
            else:
                sections.append("Direct child records: none recorded in this source dataset.")

            doc = {
                "document_id": rid,
                "document_type": "payanarsstype_record",
                "source_file": source_path.name,
                "source_record": record,
                "metadata": {
                    "Id": rid,
                    "ParentId": parent_id,
                    "Name": clean(record.get("Name")),
                    "PayanarssTypeId": type_id,
                    "parent_name": clean(parent.get("Name")) if parent else None,
                    "type_name": clean(type_record.get("Name")) if type_record else None,
                    "hierarchy_path": path,
                    "child_ids": [clean(c.get("Id")) for c in child_records],
                    "child_count": len(child_records),
                    "is_root": rid == parent_id,
                },
                "text": "\n".join(sections),
            }
            out.write(json.dumps(doc, ensure_ascii=False) + "\n")

    print(f"Source records: {len(records)}")
    print(f"Root records: {len(roots)}")
    print(f"Knowledge documents written: {len(records)}")
    print(f"Unresolved ParentId references: {len(unresolved_parents)}")
    print(f"Unresolved PayanarssTypeId references: {len(unresolved_types)}")
    print(f"Non-empty Attributes: {sum(bool(r.get('Attributes')) for r in records)}")
    print(f"Output: {output_path.resolve()}")

    if unresolved_parents:
        print("WARNING unresolved parents:", unresolved_parents[:10])
    if unresolved_types:
        print("WARNING unresolved type references:", unresolved_types[:10])


if __name__ == "__main__":
    main()
