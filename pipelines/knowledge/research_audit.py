"""Read-only Agricultural RAG research snapshot. Never provisions or publishes.

Run in the existing backend image with this repository mounted at /research.
Large/private source bytes stay under the ignored .runtime directory.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import inspect
import json
from pathlib import Path
import platform
import re
import shutil
import sys
import time
import unicodedata


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else dumps(value).encode()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(dumps(row) + "\n" for row in rows), encoding="utf-8")


def table(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold().replace("đ", "d")) if not unicodedata.combining(c))


def package_check(root, out):
    package = root / "agro_rag_complete_research"
    manifest = json.loads((package / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
    checks = []
    for name, expected in manifest["files"].items():
        data = (package / name).read_bytes()
        checks.append({"file": name, "bytes": len(data), "sha256": digest(data),
                       "matches_package": digest(data) == expected["sha256"] and len(data) == expected["bytes"]})
    if not all(r["matches_package"] for r in checks):
        raise ValueError("Research input package changed; retain and review the original manifest.")
    queries = [json.loads(line) for line in (package / "rag_queries_seed_300.jsonl").read_text(encoding="utf-8").splitlines()]
    qrels = [json.loads(line) for line in (package / "rag_qrels_template.jsonl").read_text(encoding="utf-8").splitlines()]
    review = list(csv.DictReader((package / "rag_qa_review_template.csv").open(encoding="utf-8-sig")))
    human = [json.loads(line) for line in (package / "llm_human_review_template.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(queries) == len(qrels) == len(review) == 300
    assert len({q["qid"] for q in queries}) == 300
    assert {q["qid"] for q in queries} == {q["qid"] for q in qrels} == {q["qid"] for q in review}
    # Inspect every query/field rather than inferring annotation from filename.
    assert all(q["answerability"] is None and q["gold_fact_ids"] is None and q["gold_evidence_ids"] is None for q in queries)
    assert all(q["answerable"] is None and not q["grades"] and not q["reviewer_id"] for q in qrels)
    assert all(not q["reviewer_id"] and not q["answerability"] for q in review)
    assert all(q["annotation_status"] == "UNANNOTATED" for q in human)
    family = sorted({q["family_id"] for q in queries}, key=lambda x: digest({"seed": 20261122, "family": x}))
    splits = {f: "development" if i < 12 else "validation" if i < 24 else "test" for i, f in enumerate(family)}
    queries = [{**q, "split": splits[q["family_id"]]} for q in queries]
    dataset = root / "reports/rag_benchmark/dataset"
    if not (dataset / "queries_v1.jsonl").exists():
        jsonl(dataset / "queries_v1.jsonl", queries)
        jsonl(dataset / "qrels_v1.jsonl", [{**q, "annotation_method": None, "source_revision": None} for q in qrels])
    else:
        assert [json.loads(s) for s in (dataset / "queries_v1.jsonl").read_text(encoding="utf-8").splitlines()]==queries
    write(dataset / "split_manifest.json", {"seed": 20261122, "unit": "family_id", "family_splits": splits,
          "counts": dict(Counter(q["split"] for q in queries)), "label_status": "UNANNOTATED",
          "test_policy": "No quality tuning or model selection; technical trace only until independent qrels lock."})
    write(out / "package_validation.json", {"files": checks, "queries": 300, "annotated_qrels": 0,
          "human_generation_reviews": 0, "age_basis_counts": dict(Counter(q["age_basis"] for q in queries)),
          "intent_counts": dict(Counter(q["intent"] for q in queries)), "family_count": len(family)})
    return queries


def snapshot(root, out, cache):
    sys.path.insert(0, str(root))
    from sqlalchemy import select, text
    from app.core.database import SessionLocal
    from app.core.config import get_settings
    from app import models
    from app.services.agronomy.knowledge import load_knowledge, reference_evidence_verified
    from app.services.object_store import ObjectStore
    from qdrant_client import QdrantClient
    settings = get_settings()
    cache.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "baseline_counts.json").exists():
        raise FileExistsError("Snapshot already exists: use a fresh output root/run ID.")
    package_check(root, out)
    names = ["AgroSource", "AgroSourceVersion", "AgroEvidence", "AgroFact", "CropProfile", "CropGrowthStage",
             "CropEnvironmentRequirement", "CropCarePractice", "AgroIngestRun"]
    tables = {}
    with SessionLocal() as session:
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        for name in names:
            model = getattr(models, name)
            rows = [dict(r) for r in session.execute(select(model.__table__)).mappings()]
            tables[model.__tablename__] = sorted(rows, key=dumps)
        before = {name: {"count": len(rows), "sha256": digest(rows)} for name, rows in tables.items()}
        weather_counts = {name: session.scalar(text('SELECT count(*) FROM "' + name + '"')) for name in ("forecast_runs", "forecast_values", "weather_grids")}
        records = {}
        for mode in ("reference", "published"):
            knowledge = load_knowledge(session, settings.rag_v2_release_id, mode=mode)
            records[mode] = knowledge["records"]
            jsonl(cache / (mode + "_records.jsonl"), records[mode])
        evidence_checks = []
        versions_orm = {r.source_version_id: r for r in session.scalars(select(models.AgroSourceVersion))}
        for evidence in session.scalars(select(models.AgroEvidence)):
            version = versions_orm.get(evidence.source_version_id)
            evidence_checks.append({"evidence_id": evidence.evidence_id, "source_version_id": evidence.source_version_id,
                "crop_id": evidence.crop_id, "review_status": evidence.review_status,
                "locator": evidence.locator, "exact_snapshot_match": bool(version and reference_evidence_verified(evidence, version)),
                "statement_chars": len(evidence.statement)})
        session.rollback()
    write(cache / "tables.json", tables)
    table(out / "lineage_diagnostics.csv", evidence_checks)
    sources = {r["source_id"]: r for r in tables["agro_sources"]}
    inventory, extraction, text_cache = [], [], {}
    store = ObjectStore()
    from pipelines.knowledge.ingest import extract_parts
    for version in tables["agro_source_versions"]:
        source = sources[version["source_id"]]
        started = time.perf_counter()
        row = {**source, **version, "source_status": source["lifecycle_status"], "version_status": version["lifecycle_status"]}
        try:
            raw = store.get_bytes(version["object_path"])
            actual = digest(raw)
            row.update(actual_sha256=actual, hash_match=actual == version["content_hash"], bytes=len(raw))
            ext = ".pdf" if raw.startswith(b"%PDF") else ".html" if b"<html" in raw[:2000].lower() or b"<!doctype html" in raw[:2000].lower() else Path(version["object_path"]).suffix
            path = cache / "raw" / (version["content_hash"] + ext)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            parts = extract_parts(raw, path.name)
            text_cache[version["source_version_id"]] = [{"locator": part.page_or_section, "text": part.text} for part in parts]
            write(cache / "extracted" / (version["source_version_id"] + ".json"), text_cache[version["source_version_id"]])
            row.update(format=ext.lstrip("."), extraction_status="EXTRACTED", parts=len(parts),
                extracted_chars=sum(len(p.text) for p in parts), blank_parts=sum(not p.text.strip() for p in parts))
            if ext == ".pdf":
                import fitz
                with fitz.open(path) as doc:
                    row["pdf_pages"] = len(doc)
                    row["blank_pages"] = sum(not p.get_text().strip() for p in doc)
            if version.get("extracted_text_path"):
                saved = store.get_bytes(version["extracted_text_path"])
                row.update(saved_extraction_sha256=digest(saved), saved_extraction_bytes=len(saved))
            else:
                row["saved_extraction_status"] = "NOT_AVAILABLE"
        except Exception as error:
            row.update(extraction_status="FAILED", error=type(error).__name__ + ": " + str(error))
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
        row["research_disposition"] = "REJECT" if any(x in {"REJECTED", "SUPERSEDED"} for x in (row["source_status"], row["version_status"])) else "FIX_EXTRACTION" if row["extraction_status"] != "EXTRACTED" or not row.get("hash_match") else "KEEP"
        inventory.append(row)
        extraction.append({k: row.get(k) for k in ("source_id", "source_version_id", "crop_id", "format", "bytes", "hash_match", "extraction_status", "parts", "pdf_pages", "blank_pages", "extracted_chars", "saved_extraction_status", "elapsed_ms", "research_disposition", "error")})
    table(out / "source_inventory.csv", inventory)
    write(out / "source_inventory.json", inventory)
    table(out / "extraction_qc.csv", extraction)
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    qdrant, active_points = {}, []
    for collection in client.get_collections().collections:
        info = client.get_collection(collection.name)
        item = {"count": client.count(collection.name, exact=True).count, "config": info.config.model_dump(mode="json")}
        qdrant[collection.name] = item
        if collection.name == settings.rag_v2_collection:
            offset = None
            while True:
                points, offset = client.scroll(collection.name, limit=256, offset=offset, with_vectors=True, with_payload=True)
                active_points.extend(p.model_dump(mode="json") for p in points)
                if offset is None:
                    break
    write(cache / "active_qdrant_points.json", active_points)
    indexed = {str(fid) for p in active_points for fid in p["payload"].get("fact_ids", [])}
    coverage = []
    for mode, rows in records.items():
        for crop in sorted(settings.rag_v2_allowed_crops.split(",")):
            subset = [r for r in rows if r["crop_id"] == crop]
            coverage.append({"mode": mode, "crop_id": crop, "records": len(subset), "unique_evidence": len({r["evidence_id"] for r in subset}),
                "sources": len({r["source_id"] for r in subset}), "indexed_in_active_v2": sum(r["fact_id"] in indexed for r in subset),
                "not_indexed_active_v2": sum(r["fact_id"] not in indexed for r in subset)})
    table(out / "coverage_heatmap.csv", coverage)
    breakdown = []
    for name, rows in tables.items():
        for dimension in ("crop_id", "review_status", "lifecycle_status", "release_id", "source_type", "fact_type", "age_basis"):
            if any(dimension in r for r in rows):
                breakdown.extend({"table": name, "dimension": dimension, "value": k, "count": n} for k, n in Counter(str(r.get(dimension)) for r in rows).items())
    table(out / "table_breakdown.csv", breakdown)
    public_settings = {name: getattr(settings, name) for name in ("rag_v2_enabled", "rag_v2_collection", "rag_v2_release_id", "rag_v2_top_k", "rag_v2_score_threshold", "embedding_model", "embedding_dimension", "embedding_service_url", "gemini_models", "gemini_timeout_seconds", "gemini_attempt_timeout_seconds", "gemini_max_retries")}
    public_settings["gemini_configured"] = bool(settings.gemini_api_key)
    counts = {"utc": datetime.now(timezone.utc).isoformat(), "release_id": settings.rag_v2_release_id,
        "tables": before, "weather_counts": weather_counts, "qdrant": qdrant,
        "eligible": {m: len(r) for m, r in records.items()}, "object_count": len(inventory),
        "unique_raw_hashes": len({r["content_hash"] for r in inventory}),
        "raw_hash_matches": sum(r.get("hash_match", False) for r in inventory),
        "exact_evidence_matches": sum(r["exact_snapshot_match"] for r in evidence_checks),
        "published_missing_index": sorted({r["fact_id"] for r in records["published"]} - indexed),
        "settings": public_settings, "database_read_only": True, "minio_writes": False, "active_qdrant_writes": False}
    write(out / "baseline_counts.json", counts)
    code_snapshot(root, out)
    write(out / "environment.json", {"python": sys.version, "platform": platform.platform(), "packages": dict(sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions() if d.metadata["Name"]))})
    print(dumps({"tables": {k: v["count"] for k, v in before.items()}, "eligible": counts["eligible"], "hash_matches": counts["raw_hash_matches"], "exact_evidence_matches": counts["exact_evidence_matches"]}), flush=True)


def code_snapshot(root, out):
    paths = ["pipelines/knowledge/ingest.py", "pipelines/knowledge/agro_rag_v2.py", "backend/app/services/rag/retrieval.py",
        "backend/app/services/agro_rag_v2/retrieval.py", "backend/app/services/chat/service.py", "backend/app/services/llm/gemini.py",
        "backend/app/models/entities.py", "backend/app/core/config.py", "backend/app/services/object_store.py"]
    paths += ["backend/app/services/agronomy/" + f + ".py" for f in ("knowledge", "decision", "lifecycle", "planning", "explanation", "presentation")]
    paths += [str(p.relative_to(root)).replace("\\", "/") for p in (root / "configs/rag_sources").glob("*") if p.is_file()]
    paths += [str(p.relative_to(root)).replace("\\", "/") for p in (root / "pipelines/knowledge").glob("research_*.py")]
    paths += ["tests/test_rag_research.py"]
    paths += ["backend/app/services/chat/context.py","backend/app/services/agronomy/editor.py","backend/app/repositories/agro_rag_v2.py","backend/app/schemas/chat.py","backend/app/api/routes/chat.py","backend/app/services/agro_rag_v2/curated.py"]
    identities = []
    components = []
    for name in paths:
        local = root / name
        runtime = Path("/app") / name
        data = local.read_bytes()
        target = out / "sources/local" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        identity = {"path": name, "local_sha256": digest(data), "runtime_sha256": None, "same_bytes": None}
        if runtime.exists():
            current = runtime.read_bytes()
            identity.update(runtime_sha256=digest(current), same_bytes=digest(current) == digest(data))
            dest = out / "sources/runtime" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(current)
        identities.append(identity)
        if name.endswith(".py"):
            tree = ast.parse((runtime if runtime.exists() else local).read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    components.append({"path": name, "symbol": node.name, "line": node.lineno, "end_line": node.end_lineno, "status": "EXISTS"})
    table(out / "component_evidence.csv", components)
    write(out / "code_identity.json", identities)
    # Keep exact original prompt assembly source, not an invented system prompt.
    from app.services.llm.gemini import GeminiClient
    prompts = []
    for method in ("express_advice", "answer", "arrange_advisory", "_structured"):
        fn = getattr(GeminiClient, method)
        source = inspect.getsource(fn)
        path = out / "sources/prompts" / (method + ".py.txt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        prompts.append({"method": method, "path": str(path), "sha256": digest(source.encode()), "line": inspect.getsourcelines(fn)[1]})
    write(out / "prompt_registry.json", {"status": "VERIFIED_RUNTIME_SOURCE", "system_instruction_parameter": "ABSENT; rules are concatenated in interactions input", "prompts": prompts})


def qc_replay(root, out, cache):
    """Re-run QC from locked raw bytes, preserving the original harness errors."""
    sys.path.insert(0, str(root))
    from pipelines.knowledge.ingest import extract_parts
    from app.services.object_store import ObjectStore
    archive=out / "failed_runs/run_20261122_v2_qc_adapter"
    archive.mkdir(parents=True,exist_ok=False)
    for name in ("source_inventory.json","source_inventory.csv","extraction_qc.csv","coverage_heatmap.csv"):
        shutil.copyfile(out/name,archive/name)
    write(archive / "failed_run.json",{"status":"PARTIAL_FAILED","error":"Incorrect extract_parts adapter (expected bytes, filename) and CSV crop iteration over a string; snapshot hashes/counts remain valid.","scope":"QC harness only; not 51 failed source documents"})
    inventory=json.loads((out / "source_inventory.json").read_text(encoding="utf-8"))
    store=ObjectStore()
    for row in inventory:
        for name in ("error","extraction_status","research_disposition"):
            row.pop(name,None)
        paths=list((cache / "raw").glob(row["content_hash"]+".*"))
        started=time.perf_counter()
        try:
            assert len(paths)==1
            raw=paths[0].read_bytes()
            assert digest(raw)==row["content_hash"]
            parts=extract_parts(raw,paths[0].name)
            write(cache / "extracted" / (row["source_version_id"]+".json"),[{"locator":p.page_or_section,"text":p.text} for p in parts])
            row.update(extraction_status="EXTRACTED",parts=len(parts),extracted_chars=sum(len(p.text) for p in parts),blank_parts=sum(not p.text.strip() for p in parts))
            if paths[0].suffix==".pdf":
                import fitz
                with fitz.open(paths[0]) as doc:
                    row.update(pdf_pages=len(doc),blank_pages=sum(not p.get_text().strip() for p in doc))
            if row.get("extracted_text_path"):
                saved=store.get_bytes(row["extracted_text_path"])
                row.update(saved_extraction_sha256=digest(saved),saved_extraction_bytes=len(saved),saved_extraction_status="READ_FROM_MINIO")
            else:
                row["saved_extraction_status"]="NOT_AVAILABLE"
        except Exception as error:
            row.update(extraction_status="FAILED",error=type(error).__name__+": "+str(error))
        row["elapsed_ms"]=1000*(time.perf_counter()-started)
        row["research_disposition"]="REJECT" if any(v in {"REJECTED","SUPERSEDED"} for v in (row["source_status"],row["version_status"])) else "FIX_EXTRACTION" if row["extraction_status"]!="EXTRACTED" else "KEEP"
        row["rights_status"]=(row.get("source_metadata",{}).get("rights_inspection") or {}).get("status","UNVERIFIED")
    table(out/"source_inventory.csv",inventory)
    write(out/"source_inventory.json",inventory)
    table(out/"extraction_qc.csv",[{k:r.get(k) for k in ("source_id","source_version_id","crop_id","format","bytes","hash_match","extraction_status","parts","pdf_pages","blank_pages","extracted_chars","saved_extraction_status","elapsed_ms","research_disposition","error")} for r in inventory])
    indexed={fid for p in json.loads((cache/"active_qdrant_points.json").read_text(encoding="utf-8")) for fid in p["payload"].get("fact_ids",[])}
    coverage=[]
    for mode in ("reference","published"):
        records=[json.loads(line) for line in (cache/(mode+"_records.jsonl")).read_text(encoding="utf-8").splitlines()]
        for crop in sorted({r["crop_id"] for r in records}):
            subset=[r for r in records if r["crop_id"]==crop]
            coverage.append({"mode":mode,"crop_id":crop,"records":len(subset),"unique_evidence":len({r["evidence_id"] for r in subset}),"sources":len({r["source_id"] for r in subset}),"indexed_in_active_v2":sum(r["fact_id"] in indexed for r in subset),"not_indexed_active_v2":sum(r["fact_id"] not in indexed for r in subset)})
    table(out/"coverage_heatmap.csv",coverage)
    print(dumps({"qc_replay":dict(Counter(r["extraction_status"] for r in inventory)),"coverage_rows":len(coverage)}),flush=True)


def verify_protected(root, out, cache, label):
    from app.core.database import SessionLocal
    from app.core.config import get_settings
    from app import models
    from sqlalchemy import select,text
    from qdrant_client import QdrantClient
    before=json.loads((out/"baseline_counts.json").read_text(encoding="utf-8"))
    current={}
    with SessionLocal() as session:
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        for name in ("AgroSource","AgroSourceVersion","AgroEvidence","AgroFact","CropProfile","CropGrowthStage","CropEnvironmentRequirement","CropCarePractice","AgroIngestRun"):
            model=getattr(models,name)
            rows=sorted([dict(r) for r in session.execute(select(model.__table__)).mappings()],key=dumps)
            current[model.__tablename__]={"count":len(rows),"sha256":digest(rows)}
        weather={name:{"count":session.scalar(text('SELECT count(*) FROM "'+name+'"')),
            "md5_sorted_row_hashes":session.scalar(text('SELECT md5(string_agg(md5(t::text), \'\' ORDER BY md5(t::text))) FROM "'+name+'" t'))} for name in ("forecast_runs","forecast_values","weather_grids")}
        session.rollback()
    client=QdrantClient(url=get_settings().qdrant_url,timeout=60)
    points,offset=client.scroll(get_settings().rag_v2_collection,limit=256,with_payload=True,with_vectors=True)
    assert offset is None,"Implement pagination before verifying a larger active corpus"
    old=json.loads((cache/"active_qdrant_points.json").read_text(encoding="utf-8"))
    result={"label":label,"utc":datetime.now(timezone.utc).isoformat(),"rag_tables_unchanged":current==before["tables"],"tables":current,
        "weather_counts_match_initial":all(weather[n]["count"]==before["weather_counts"][n] for n in weather),"weather":weather,
        "active_v2_points_payload_vectors_unchanged":digest(sorted(old,key=dumps))==digest(sorted([p.model_dump(mode="json") for p in points],key=dumps))}
    write(out/("protected_"+label+".json"),result)
    assert result["rag_tables_unchanged"] and result["weather_counts_match_initial"] and result["active_v2_points_payload_vectors_unchanged"]
    print(dumps({k:v for k,v in result.items() if isinstance(v,bool)}),flush=True)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("command", choices=["snapshot","qc","verify","code"])
    parser.add_argument("--root", type=Path, default=Path("/research"))
    parser.add_argument("--out", type=Path, default=Path("/research/reports/rag_audit"))
    parser.add_argument("--cache", type=Path, default=Path("/research/.runtime/rag_research/run_20261122_v1"))
    parser.add_argument("--label",default="after")
    args = parser.parse_args()
    if args.command=="snapshot":
        snapshot(args.root, args.out, args.cache)
    elif args.command=="qc":
        qc_replay(args.root,args.out,args.cache)
    elif args.command=="code":
        code_snapshot(args.root,args.out)
    else:
        verify_protected(args.root,args.out,args.cache,args.label)


if __name__ == "__main__":
    main()
