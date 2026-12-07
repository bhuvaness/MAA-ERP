#!/usr/bin/env python3
"""Upsert existing PayanarssType embeddings into an existing Pinecone index.

Run from ai-knowledge:
    python scripts/store_payanarsstype_pinecone.py

Install:
    pip install pinecone

Set PINECONE_API_KEY as an environment variable. Never hardcode the key.
The existing index must have dimension 384 and cosine metric.
"""
import argparse
import json
import os
from pathlib import Path
from pinecone import Pinecone
from dotenv import load_dotenv

def read_jsonl(path):
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON at line {line_no}: {exc}") from exc
    return rows


def metadata_for(row):
    source = row.get("metadata") or {}
    hierarchy = source.get("hierarchy_path") or []
    values = {
        "document_id": str(row.get("document_id") or ""),
        "chunk_index": int(row.get("chunk_index", 0)),
        "chunk_count": int(row.get("chunk_count", 1)),
        "document_type": str(row.get("document_type") or ""),
        "source_file": str(row.get("source_file") or ""),
        "token_count": int(row.get("token_count", 0)),
        "embedding_model": str(row.get("embedding_model") or ""),
        "Id": str(source.get("Id") or ""),
        "ParentId": str(source.get("ParentId") or ""),
        "Name": str(source.get("Name") or ""),
        "PayanarssTypeId": str(source.get("PayanarssTypeId") or ""),
        "hierarchy_path": " > ".join(str(x) for x in hierarchy),
        "text": str(row.get("text") or ""),
    }
    return {k: v for k, v in values.items() if v is not None and v != ""}


def main():
    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(project_root / ".env")

    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="output/PayanarssType_Embeddings.jsonl")
    parser.add_argument("--host", default= os.getenv("PTS_PINECONE_INDEX"))
    parser.add_argument("--namespace", default="payanarsstype")
    parser.add_argument("--batch-size", type=int, default=100)

    args = parser.parse_args()
    input_path = (project_root / args.input).resolve()

    if not input_path.exists():
        raise FileNotFoundError(f"Embedding file not found: {input_path}")

    api_key = os.getenv("VITE_PINECONE_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "PINECONE_API_KEY is not set. Configure it in your environment; "
            "do not put the API key in this script."
        )

    rows = read_jsonl(input_path)
    if not rows:
        raise ValueError("Embedding JSONL contains no records.")

    vectors, seen = [], set()
    dimensions = None
    for line_no, row in enumerate(rows, 1):
        vector_id = row.get("chunk_id")
        values = row.get("embedding")
        text = row.get("text")
        if not vector_id or not isinstance(values, list) or not values:
            raise ValueError(f"Missing chunk_id or embedding at line {line_no}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Missing text at line {line_no}")
        if vector_id in seen:
            raise ValueError(f"Duplicate chunk_id: {vector_id}")
        seen.add(vector_id)

        if dimensions is None:
            dimensions = len(values)
        elif len(values) != dimensions:
            raise ValueError(f"Inconsistent vector dimensions at line {line_no}")

        vectors.append({
            "id": str(vector_id),
            "values": [float(v) for v in values],
            "metadata": metadata_for(row),
        })

    if dimensions != 384:
        raise ValueError(f"Expected 384 dimensions, found {dimensions}")

    pc = Pinecone(api_key=api_key)
    index = pc.Index(host=args.host)

    print(f"Index host: {args.host}")
    print(f"Namespace: {args.namespace}")
    print(f"Vectors to upsert: {len(vectors)}")
    print(f"Vector dimensions: {dimensions}")

    for start in range(0, len(vectors), args.batch_size):
        batch = vectors[start:start + args.batch_size]
        index.upsert(vectors=batch, namespace=args.namespace)
        print(f"Upserted {min(start + len(batch), len(vectors))}/{len(vectors)}")

    stats = index.describe_index_stats()
    namespaces = stats.get("namespaces") or {}
    ns = namespaces.get(args.namespace) or {}
    print("\nPinecone upsert completed.")
    print(f"Namespace vector count: {ns.get('vector_count', 'not returned')}")
    print(f"Index dimension: {stats.get('dimension', 'not returned')}")


if __name__ == "__main__":
    main()
