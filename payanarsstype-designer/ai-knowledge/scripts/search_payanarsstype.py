#!/usr/bin/env python3
"""Scoped semantic search for PayanarssType records in Pinecone.

Examples (run from ai-knowledge):
    python scripts/search_payanarsstype.py --query "Sales Order and its line items"
    python scripts/search_payanarsstype.py --query "Sales Order and its line items" --scope-node CustomerSalesOrder --limit 50 --candidate-k 400
    python scripts/search_payanarsstype.py --query "Purchase Indent line items" --scope-node PurchaseIndent --limit 50 --candidate-k 400

This version filters candidate chunks by the exact hierarchy node before ranking
unique PayanarssType records. It prevents semantically similar records from a
different business document (e.g. PurchaseIndentLine) leaking into Sales Order
results.
"""

import argparse
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from pinecone import Pinecone
from sentence_transformers import SentenceTransformer

from pathlib import Path
from datetime import datetime

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_NAMESPACE = "payanarsstype"

# Query phrases mapped to exact node names present in the PayanarssType hierarchy.
# Extend this mapping as new business document names are introduced.
SCOPE_ALIASES = {
    "sales order": "CustomerSalesOrder",
    "customer sales order": "CustomerSalesOrder",
    "purchase indent": "PurchaseIndent",
    "purchase requisition": "PurchaseIndent",
}


def read_value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def infer_scope_node(query):
    normalized = re.sub(r"[^a-z0-9]+", " ", query.lower()).strip()
    # Prefer the longest phrase to avoid matching a shorter alias first.
    for phrase in sorted(SCOPE_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", normalized):
            return SCOPE_ALIASES[phrase]
    return None


def hierarchy_contains_node(hierarchy_path, scope_node):
    if not hierarchy_path or not scope_node:
        return False
    # Hierarchy is stored as "A > B > C". Compare complete nodes, not substrings.
    nodes = [part.strip().casefold() for part in str(hierarchy_path).split(">")]
    return scope_node.casefold() in nodes


def main():
    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(project_root / ".env", override=True)

    parser = argparse.ArgumentParser(
        description="Search PayanarssType records with optional hierarchy scoping."
    )
    parser.add_argument("--query", required=True, help="Natural-language search query.")
    parser.add_argument("--limit", type=int, default=50, help="Unique records to display.")
    parser.add_argument(
        "--candidate-k", type=int, default=400,
        help="Pinecone chunks to retrieve before scope filtering and deduplication.",
    )
    parser.add_argument("--namespace", default=DEFAULT_NAMESPACE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--scope-node",
        default=None,
        help="Exact hierarchy node to restrict results, e.g. CustomerSalesOrder.",
    )
    parser.add_argument(
        "--min-similarity", type=float, default=None,
        help="Optional minimum cosine similarity percentage, e.g. 30.",
    )
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be at least 1.")
    if args.candidate_k < args.limit:
        parser.error("--candidate-k should be >= --limit.")
    if args.min_similarity is not None and not 0 <= args.min_similarity <= 100:
        parser.error("--min-similarity must be between 0 and 100.")

    scope_node = args.scope_node or infer_scope_node(args.query)

    api_key = os.getenv("VITE_PINECONE_API_KEY")
    index_host = os.getenv("PTS_PINECONE_INDEX")
    if not api_key:
        raise EnvironmentError("VITE_PINECONE_API_KEY is missing in ai-knowledge/.env")
    if not index_host:
        raise EnvironmentError("VITE_PINECONE_INDEX_HOST is missing in ai-knowledge/.env")

    print(f"Loading embedding model: {args.model}")
    model = SentenceTransformer(args.model)
    query_vector = model.encode(
        args.query, convert_to_numpy=True, normalize_embeddings=True
    )
    if query_vector.shape[0] != 384:
        raise ValueError(f"Expected 384 dimensions; got {query_vector.shape[0]}.")

    pc = Pinecone(api_key=api_key)
    index = pc.Index(host=index_host)
    stats = index.describe_index_stats()
    dimension = read_value(stats, "dimension")
    if dimension != 384:
        raise ValueError(
            f"Connected index dimension is {dimension}; expected 384. Check .env."
        )

    print(f"Index host: {index_host}")
    print(f"Namespace: {args.namespace}")
    print(f"Query: {args.query}")
    print(f"Scope node: {scope_node or 'Not specified (global search)'}")
    print(f"Candidate chunks: {args.candidate_k}")

    response = index.query(
        vector=query_vector.tolist(),
        top_k=args.candidate_k,
        namespace=args.namespace,
        include_metadata=True,
    )
    matches = read_value(response, "matches", []) or []
    if not matches:
        print("No matching chunks found.")
        return

    # Apply business-document scope before deduplication/ranking.
    scoped_matches = []
    for match in matches:
        metadata = read_value(match, "metadata", {}) or {}
        if scope_node and not hierarchy_contains_node(
            metadata.get("hierarchy_path"), scope_node
        ):
            continue
        scoped_matches.append(match)

    best_by_record = {}
    for match in scoped_matches:
        score = read_value(match, "score")
        metadata = read_value(match, "metadata", {}) or {}
        chunk_id = read_value(match, "id", "Unknown")
        record_id = metadata.get("Id") or metadata.get("document_id") or chunk_id
        if score is None:
            continue

        score = float(score)
        if args.min_similarity is not None and score * 100 < args.min_similarity:
            continue

        previous = best_by_record.get(record_id)
        if previous is None or score > previous["score"]:
            best_by_record[record_id] = {
                "score": score,
                "chunk_id": chunk_id,
                "metadata": metadata,
            }

    ranked = sorted(
        best_by_record.items(), key=lambda item: item[1]["score"], reverse=True
    )[:args.limit]

    print("\n" + "=" * 88)
    print(f"Candidate chunks retrieved : {len(matches)}")
    print(f"Chunks after scope filter  : {len(scoped_matches)}")
    print(f"Unique records returned    : {len(ranked)}")
    print("Similarity % = cosine similarity × 100; it is not a confidence probability.")
    print("=" * 88)

    if not ranked:
        print("No records matched this scope. Increase --candidate-k or verify --scope-node.")
        return

    OUTPUT_DIR = Path(__file__).resolve().parent / "output"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output_file = OUTPUT_DIR / "PayanarssType_Search_Results.txt"

    for rank, (record_id, result) in enumerate(ranked, start=1):
        metadata = result["metadata"]
        
    with output_file.open("a", encoding="utf-8") as file:
        file.write(f"Search Date: {datetime.now()}\n")
        file.write("=" * 80 + "\n\n")
        file.write(str(metadata) + "\n\n")

        def field(name, fallback="Not available"):
            value = metadata.get(name)
            return value if value not in (None, "") else fallback

        print(f"\n#{rank} | Similarity: {result['score'] * 100:.2f}%")
        print(f"Name             : {field('Name')}")
        print(f"Record ID        : {record_id}")
        print(f"Parent ID        : {field('ParentId')}")
        print(f"PayanarssType ID : {field('PayanarssTypeId')}")
        print(f"Hierarchy        : {field('hierarchy_path')}")
        print(f"Best matching chunk: {result['chunk_id']}")
        print("\nRetrieved knowledge:")
        print(field("text", "No text metadata was stored for this vector."))
        print("-" * 88)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nSearch cancelled.")
        sys.exit(130)
