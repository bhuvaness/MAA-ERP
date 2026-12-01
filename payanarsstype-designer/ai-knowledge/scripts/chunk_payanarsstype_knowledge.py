#!/usr/bin/env python3
"""
Create token-aware, hierarchy-preserving chunks from PayanarssType knowledge JSONL.

Install:
    pip install sentence-transformers

Run from the project root:
    python chunk_payanarsstype_knowledge.py

Optional:
    python chunk_payanarsstype_knowledge.py \
        --input output/PayanarssType_Knowledge.jsonl \
        --output output/PayanarssType_Chunks.jsonl \
        --model sentence-transformers/all-MiniLM-L6-v2 \
        --max-tokens 220 \
        --overlap 30
"""

import argparse
import json
from pathlib import Path
from sentence_transformers import SentenceTransformer


def read_jsonl(path):
    documents = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if line.strip():
                try:
                    documents.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
    return documents


def build_identity_prefix(document):
    metadata = document.get("metadata", {})
    hierarchy = metadata.get("hierarchy_path") or []
    return "\n".join([
        "Knowledge domain: PayanarssType metadata library",
        f"Record name: {metadata.get('Name', '')}",
        f"Record ID: {metadata.get('Id', document.get('document_id', ''))}",
        f"Parent ID: {metadata.get('ParentId', '')}",
        f"PayanarssType ID: {metadata.get('PayanarssTypeId', '')}",
        "Hierarchy path: " + " > ".join(hierarchy),
    ])


def split_token_ids(token_ids, budget, overlap):
    if budget <= 0:
        raise ValueError(
            "Identity metadata consumes the entire token budget. "
            "Increase --max-tokens."
        )

    chunks = []
    start = 0
    while start < len(token_ids):
        end = min(start + budget, len(token_ids))
        chunks.append(token_ids[start:end])
        if end >= len(token_ids):
            break
        start = end - overlap
    return chunks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        default="output/PayanarssType_Knowledge.jsonl",
        help="Input knowledge JSONL file",
    )
    parser.add_argument(
        "--output",
        default="output/PayanarssType_Chunks.jsonl",
        help="Output chunks JSONL file",
    )
    parser.add_argument(
        "--model",
        default="sentence-transformers/all-MiniLM-L6-v2",
        help="Sentence Transformers model used for tokenization",
    )
    parser.add_argument("--max-tokens", type=int, default=220)
    parser.add_argument("--overlap", type=int, default=30)
    args = parser.parse_args()

    if args.max_tokens < 64:
        raise ValueError("--max-tokens should be at least 64.")
    if args.overlap < 0 or args.overlap >= args.max_tokens:
        raise ValueError("--overlap must be >= 0 and smaller than --max-tokens.")

    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(
            f"Input file not found: {input_path.resolve()}\n"
            "Run generate_payanarsstype_knowledge.py first, or pass --input."
        )

    model = SentenceTransformer(args.model)
    tokenizer = model.tokenizer
    model_limit = getattr(model, "max_seq_length", 256)
    effective_limit = min(args.max_tokens, model_limit - 2)

    documents = read_jsonl(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_chunks = 0
    max_observed_tokens = 0

    with output_path.open("w", encoding="utf-8") as output:
        for document in documents:
            metadata = document.get("metadata", {})
            record_id = metadata.get("Id") or document.get("document_id")
            source_text = document.get("text", "")
            prefix = build_identity_prefix(document)

            prefix_ids = tokenizer.encode(prefix, add_special_tokens=False)

            # The source text already starts with identity lines. Remove those
            # from the chunk body because the identity prefix is repeated in
            # every chunk separately.
            description_marker = "\\nDescription: "
            if description_marker in source_text:
                body_text_source = "Description: " + source_text.split(
                    description_marker, 1
                )[1]
            else:
                body_text_source = source_text

            body_ids = tokenizer.encode(
                body_text_source, add_special_tokens=False
            )

            # Reserve room for identity metadata in every chunk.
            body_budget = effective_limit - len(prefix_ids)
            if body_budget <= 0:
                raise ValueError(
                    f"Identity prefix for record {record_id} is too long."
                )

            body_overlap = min(args.overlap, max(0, body_budget - 1))
            token_chunks = split_token_ids(body_ids, body_budget, body_overlap)

            for chunk_index, token_chunk in enumerate(token_chunks):
                body_text = tokenizer.decode(
                    token_chunk,
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True,
                )
                embedding_text = prefix + "\n\nRecord content:\n" + body_text

                # Count actual tokens including the repeated identity context.
                final_ids = tokenizer.encode(
                    embedding_text, add_special_tokens=True
                )
                max_observed_tokens = max(max_observed_tokens, len(final_ids))
                if len(final_ids) > model_limit:
                    raise ValueError(
                        f"Chunk exceeds model limit for record {record_id}: "
                        f"{len(final_ids)} > {model_limit}"
                    )

                chunk = {
                    "chunk_id": f"{record_id}::chunk_{chunk_index:03d}",
                    "document_id": document.get("document_id", record_id),
                    "chunk_index": chunk_index,
                    "chunk_count": len(token_chunks),
                    "document_type": document.get("document_type"),
                    "source_file": document.get("source_file"),
                    "metadata": metadata,
                    "source_record": document.get("source_record"),
                    "token_count": len(final_ids),
                    "text": embedding_text,
                }
                output.write(json.dumps(chunk, ensure_ascii=False) + "\n")
                total_chunks += 1

    print(f"Source knowledge documents: {len(documents)}")
    print(f"Chunks generated: {total_chunks}")
    print(f"Model: {args.model}")
    print(f"Model maximum sequence length: {model_limit}")
    print(f"Maximum observed chunk tokens: {max_observed_tokens}")
    print(f"Output: {output_path.resolve()}")


if __name__ == "__main__":
    main()
