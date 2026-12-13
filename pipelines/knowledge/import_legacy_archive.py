"""Optional one-way importer for the existing local acquisition archive.

It deliberately accepts only records previously marked successful and vetted
for review/acceptance. It does not resurrect the legacy crawler or treat its
documents as trusted automatically.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Document
from app.services.object_store import ObjectStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Queue vetted text from the existing local RAG archive.")
    parser.add_argument("--manifest", type=Path, default=Path("data/agri_rag/archive/archive_documents.jsonl"))
    parser.add_argument("--limit", type=int, default=0)
    arguments = parser.parse_args()
    root = Path.cwd()
    queued = 0
    store = ObjectStore()
    with arguments.manifest.open(encoding="utf-8") as handle, SessionLocal() as session:
        for line in handle:
            record = json.loads(line)
            if record.get("extraction_status") != "SUCCESS" or record.get("vetting_status") != "ACCEPTED":
                continue
            path = root / Path(str(record["clean_path"]).replace("\\", "/"))
            if not path.is_file():
                continue
            content = path.read_bytes()
            existing = session.scalar(select(Document).where(Document.content_hash == record.get("content_hash")))
            if existing:
                continue
            crop_tags = [crop for crop in record.get("crop_keys", []) if crop in {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}]
            document = Document(
                title=str(record.get("title") or record.get("source_id")),
                source_org=record.get("publisher_name") or None,
                source_url=record.get("canonical_url") or record.get("final_url") or None,
                object_path=f"legacy-archive/{record['source_id']}.txt",
                content_hash=record.get("content_hash"),
                status="queued",
                crop_tags=crop_tags,
                geography="Vietnam",
            )
            store.put_bytes(document.object_path, content, "text/plain; charset=utf-8")
            session.add(document)
            queued += 1
            if arguments.limit and queued >= arguments.limit:
                break
        session.commit()
    print(json.dumps({"queued": queued, "note": "Run ingest.py once for each queued document."}))


if __name__ == "__main__":
    main()
