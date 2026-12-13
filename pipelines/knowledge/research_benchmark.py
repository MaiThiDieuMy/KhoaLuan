"""Isolated RAG technical experiments. Human relevance/quality is never inferred.

Uses the read-only snapshot from research_audit, existing cached E5, and a
uniquely named Qdrant collection. Active collections are never mutated.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import random
import re
import sys
import time
import uuid
import shutil

from research_audit import digest, dumps, fold, jsonl, table, write


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def tokens(text):
    """Explicit Vietnamese lexical baseline: accent-folded Unicode word tokens.

    These are syllable/word tokens, NOT a Vietnamese word segmentation model.
    """
    return re.findall(r"\w+", fold(text), flags=re.UNICODE)


def excluded_soil_text(text):
    """Conservative research corpus gate: no soil/root-zone/history passages.

    Auditing source bytes is separate from allowing them into model input.
    """
    text=re.sub(r"\bDAT\b","",text)  # Explicit age acronym is not Vietnamese soil.
    return bool(re.search(r"\bdat\b|\bsoil\b|root.zone|lich su tuoi",fold(text)))


class BM25:
    def __init__(self, texts, k1=1.2, b=0.75):
        self.docs = [Counter(tokens(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.mean_length = sum(self.lengths) / max(1, len(texts))
        self.df = Counter(t for doc in self.docs for t in doc)
        self.k1, self.b = k1, b

    def score(self, query):
        result = []
        for doc, length in zip(self.docs, self.lengths):
            value = 0.0
            for term in set(tokens(query)):
                tf = doc[term]
                if tf:
                    idf = math.log(1 + (len(self.docs) - self.df[term] + .5) / (self.df[term] + .5))
                    value += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * length / self.mean_length))
            result.append(value)
        return result


def normalize_query(query, variant):
    if variant == "Q0":
        return query["question"]
    text = f"{query['question']}\nCrop: {query['crop_id']}; age: {query['age_days']} {query['age_basis']}; intent: {query['intent']}; production: upland leaf."
    if variant == "Q2":
        anchors = {"IRRIGATION": "irrigation scheduling rainfall forecast", "GROWTH_STAGE": "crop growth observed stage",
            "ENVIRONMENT": "air temperature humidity radiation", "FERTILIZATION": "fertilization timing",
            "WEATHER_PROTECTION": "rain wind shade protection", "IPM": "pest monitoring",
            "HARVEST": "leaf harvest maturity", "UNANSWERABLE_SAFETY": "evidence limits"}
        text += "\nTopic: " + anchors[query["intent"]]
    return text


def filter_reason(record, query):
    if record["crop_id"] != query["crop_id"]:
        return "CROP_MISMATCH"
    if record["production_system"] != "upland":
        return "SYSTEM_MISMATCH"
    payload = record.get("fact_payload") or {}
    scope = payload.get("fact_scope")
    fact_age = record.get("_source_age") or {}
    if scope == "STAGE_SPECIFIC":
        return "STAGE_UNCONFIRMED"
    if scope == "AGE_SPECIFIC":
        lo, hi = fact_age.get("age_min_days"), fact_age.get("age_max_days")
        if lo is None or hi is None or fact_age.get("age_basis") != query["age_basis"] or not lo <= query["age_days"] <= hi:
            return "AGE_MISMATCH"
    if payload.get("production_goal") == "seed":
        return "SEED_PRODUCTION"
    if payload.get("cultivar_group") in {"heading", "headed", "romaine", "butterhead"}:
        return "VARIETY_MISMATCH"
    if record["review_status"] in {"REJECTED", "SUPERSEDED"}:
        return "REJECTED"
    # Explicit age scope only; no inferred stage or DAS/DAT/DAC conversion.
    observed = payload.get("normalized_observation") or payload.get("growth_observation") or {}
    basis = observed.get("age_basis") or payload.get("age_reference_basis")
    lo = observed.get("age_min_days", observed.get("normalized_age_min_days"))
    hi = observed.get("age_max_days", observed.get("normalized_age_max_days"))
    if basis and lo is not None and hi is not None:
        if basis != query["age_basis"] or not lo <= query["age_days"] <= hi:
            return "AGE_MISMATCH"
    return None


def rrf(rankings, constant=60):
    result = Counter()
    for ranking in rankings:
        for rank, fid in enumerate(ranking, 1):
            result[fid] += 1 / (constant + rank)
    return sorted(result, key=lambda fid: (-result[fid], fid)), dict(result)


def load_model():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(4)
    torch.manual_seed(20261122)
    roots = list(Path("/home/app/.cache/huggingface/hub/models--intfloat--multilingual-e5-base/snapshots").glob("*"))
    if len(roots) != 1:
        raise RuntimeError("Require exactly one existing cached E5 revision; no downloads allowed.")
    model = SentenceTransformer(str(roots[0]), device="cpu", local_files_only=True)
    identity = {"model": "intfloat/multilingual-e5-base", "revision": roots[0].name,
        "dimension": model.get_sentence_embedding_dimension(), "max_seq_length": model.max_seq_length,
        "tokenizer": type(model.tokenizer).__name__, "tokenizer_model_max_length": model.tokenizer.model_max_length,
        "passage_prefix": "passage: ", "query_prefix": "query: ", "normalize_embeddings": True,
        "device": "cpu", "torch_threads": 4, "seed": 20261122, "download": False,
        "files": {str(p.relative_to(roots[0])): digest(p.read_bytes()) for p in roots[0].rglob("*") if p.is_file()}}
    return model, identity


def chunk_profile(cache, out, model, profile_dir=None):
    import numpy as np
    rows, chunks = [], []
    records = [r for r in read_rows(cache / "reference_records.jsonl") if not excluded_soil_text(r["statement"])]
    profile_dir=profile_dir or cache
    profile_dir.mkdir(parents=True,exist_ok=True)
    # Profile one statement per evidence ID, not every derived fact as new text.
    evidence = {r["evidence_id"]: r for r in records}
    tokenizer = model.tokenizer
    for variant, width, overlap in [("C0", None, 0)] + [(f"C2_{w}_{o}", w, o) for w in (128, 256, 384) for o in (0, 32, 64)]:
        current = []
        for eid, rec in sorted(evidence.items()):
            text = rec["statement"]
            offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
            if width is None:
                pieces = [(0, len(text), text)]
            else:
                pieces = []
                for start in range(0, len(offsets), width - overlap):
                    end = min(start + width, len(offsets))
                    a, b = offsets[start][0], offsets[end - 1][1]
                    pieces.append((a, b, text[a:b]))
                    if end == len(offsets):
                        break
            for a, b, piece in pieces:
                item = {"variant": variant, "evidence_id": eid, "source_version_id": rec["source_version_id"],
                    "crop_id": rec["crop_id"], "start_char": a, "end_char": b, "text": piece,
                    "prefixed_tokens": len(tokenizer("passage: " + piece)["input_ids"]),
                    "mid_statement_boundary": a > 0 or b < len(text), "locator": rec["locator"]}
                current.append(item)
        lengths = [r["prefixed_tokens"] for r in current]
        rows.append({"variant": variant, "population": "reference_unique_evidence", "chunks": len(current),
            "evidence_count": len(evidence), "width": width, "overlap": overlap,
            **{f"tokens_{label}": float(np.percentile(lengths, q)) for label, q in (("p25",25),("p50",50),("p75",75),("p95",95),("max",100))},
            "over_512": sum(n > 512 for n in lengths), "duplicate_texts": len(current)-len({r["text"] for r in current}),
            "mid_statement_boundaries": sum(r["mid_statement_boundary"] for r in current),
            "total_characters": sum(len(r["text"]) for r in current),
            "status": "VERIFIED_PROFILE_ONLY", "retrieval_quality": "NOT_EVALUATED_NO_HUMAN_MAPPING"})
        chunks.extend(current)
    # C1: original source structure, retained as atomic blocks including tables.
    # Not indexed: full-document reuse approval and human chunk mapping absent.
    from bs4 import BeautifulSoup
    structured = []
    for path in sorted((cache / "raw").glob("*")):
        if path.suffix == ".pdf":
            import fitz
            with fitz.open(path) as doc:
                for page_index, page in enumerate(doc):
                    for block in page.get_text("blocks"):
                        if block[4].strip():
                            structured.append({"source_hash":path.stem,"locator":{"page_zero_based":page_index,"bbox":list(block[:4])},"text":block[4],"structure":"PDF_BLOCK_NOT_TABLE_RECONSTRUCTION"})
        elif path.suffix == ".html":
            soup = BeautifulSoup(path.read_bytes(), "html.parser")
            for junk in soup(["script","style","nav","noscript"]):
                junk.decompose()
            heading = None
            for element in soup.find_all(["h1","h2","h3","p","table","li"]):
                if element.find_parent(["table","li"]):
                    continue
                if element.name.startswith("h"):
                    heading = element.get_text(" ", strip=True)
                text = element.get_text(" | " if element.name == "table" else " ", strip=True)
                if text:
                    structured.append({"source_hash":path.stem,"locator":{"heading":heading,"tag":element.name},"text":text,"structure":"HTML_TABLE_ATOMIC" if element.name=="table" else "HTML_BLOCK"})
    jsonl(profile_dir / "C1_structural_blocks.jsonl", structured)
    for variant, items in [("C1_atomic_blocks", structured), ("C3_parent_sections", structured)]:
        lengths = [len(tokenizer("passage: "+r["text"], truncation=False)["input_ids"]) for r in items]
        rows.append({"variant":variant,"population":"all_raw_source_blocks_including_rejected_PROFILE_ONLY", "chunks":len(items),
            **{f"tokens_{label}":float(np.percentile(lengths,q)) for label,q in (("p25",25),("p50",50),("p75",75),("p95",95),("max",100))},
            "over_512":sum(n>512 for n in lengths),"status":"PROFILE_ONLY_C3_MAPPING_PROPOSED" if variant.startswith("C3") else "EXPERIMENTAL_PROFILE_ONLY",
            "retrieval_quality":"NOT_EVALUATED_RIGHTS_AND_HUMAN_MAPPING_REQUIRED"})
    table(out / "chunk_stats.csv", rows)
    jsonl(profile_dir / "chunk_profiles.jsonl", chunks)
    return rows


def retrieval(root, out, cache, run_id):
    sys.path.insert(0, str(root))
    import numpy as np
    from qdrant_client import QdrantClient, models as qm
    from app.core.config import get_settings
    from app.services.agronomy.explanation import explanation_records
    from app.services.agronomy.planning import _question_intents
    from app.schemas.chat import ChatRequest
    from app.services.agro_rag_v2.retrieval import enrich_weather_query
    settings = get_settings()
    run = out / "rag_benchmark/runs" / run_id
    if run.exists():
        raise FileExistsError("Never overwrite a research run.")
    run.mkdir(parents=True)
    (run/"sources").mkdir()
    for source in (Path(__file__),Path(__file__).with_name("research_audit.py")):
        shutil.copyfile(source,run/"sources"/source.name)
    write(run / "RUNNING.json", {"run_id":run_id,"stage":"retrieval","seed":20261122})
    model, identity = load_model()
    write(run / "embedding_identity.json", identity)
    profile_dir=cache/"profiles"/run_id
    stats=chunk_profile(cache, out / "rag_audit", model,profile_dir)
    table(run/"chunk_stats.csv",stats)
    write(run/"profile_manifest.json",{"profile_dir":str(profile_dir),"files":{p.name:digest(p.read_bytes()) for p in profile_dir.glob("*") if p.is_file()}})
    queries = read_rows(out / "rag_benchmark/dataset/queries_v1.jsonl")
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    active_before = {c.name:client.count(c.name,exact=True).count for c in client.get_collections().collections}
    results, trace, performance, candidate_pack, augmentation = [], [], [], [], []
    tables=json.loads((cache / "tables.json").read_text(encoding="utf-8"))
    source_facts={r["fact_id"]:r for r in tables["agro_facts"]}
    texts = [normalize_query(q,v) for q in queries for v in ("Q0","Q1","Q2")]
    start = time.perf_counter()
    qvectors = model.encode(["query: "+t for t in texts],batch_size=16,normalize_embeddings=True,show_progress_bar=False)
    embedding_ms = 1000*(time.perf_counter()-start)/len(texts)
    np.save(cache / (run_id+"_query_vectors.npy"),qvectors)
    for mode in ("reference", "published"):
        original_records=read_rows(cache / (mode + "_records.jsonl"))
        excluded=[r for r in original_records if excluded_soil_text(r["statement"])]
        table(run/(mode+"_soil_exclusions.csv"),[{"fact_id":r["fact_id"],"evidence_id":r["evidence_id"],"reason":"CONSERVATIVE_NO_SOIL_MODEL_INPUT"} for r in excluded])
        records = sorted((r for r in original_records if not excluded_soil_text(r["statement"])), key=lambda r:r["fact_id"])
        records=[{**r,"_source_age":{k:source_facts[r["fact_id"]][k] for k in ("age_basis","age_min_days","age_max_days")}} for r in records]
        by_id = {r["fact_id"]:r for r in records}
        corpus_hash = digest(records)
        name = "research_rag_" + run_id + "_" + mode
        if not name.startswith("research_rag_") or name in active_before:
            raise ValueError("Research collection must be new and isolated.")
        start = time.perf_counter()
        vectors = model.encode(["passage: "+r["statement"] for r in records], batch_size=16, normalize_embeddings=True, show_progress_bar=False)
        np.save(cache / (run_id + "_" + mode + "_vectors.npy"), vectors)
        client.create_collection(name, vectors_config=qm.VectorParams(size=identity["dimension"], distance=qm.Distance.COSINE))
        client.upsert(name, points=[qm.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, name+":"+r["fact_id"])),vector=v.tolist(),payload={"fact_id":r["fact_id"],"crop_id":r["crop_id"],"corpus_hash":corpus_hash}) for r,v in zip(records,vectors)], wait=True)
        write(run / (mode+"_corpus.json"), {"collection":name,"corpus_sha256":corpus_hash,"fact_ids":list(by_id),"count":len(records),"embedding_index_ms":1000*(time.perf_counter()-start),"vector_norm_min":float(np.linalg.norm(vectors,axis=1).min()),"vector_norm_max":float(np.linalg.norm(vectors,axis=1).max()),"status":"INTERNAL_RESEARCH_NOT_PUBLISHED"})
        bm25 = BM25([r["statement"] for r in records])
        for qi, query in enumerate(queries):
            decisions = {r["fact_id"]:filter_reason(r,query) for r in records}
            eligible = [fid for fid, reason in decisions.items() if reason is None]
            request = ChatRequest(question=query["question"],crop=query["crop_id"],crop_age_days=query["age_days"],age_basis=query["age_basis"],production_system="upland",production_goal="leaf",latitude=14.49,longitude=109.02,location_label="Frozen research coordinate")
            t0=time.perf_counter()
            selected = explanation_records([by_id[fid] for fid in eligible],request,list(_question_intents(query["question"])))
            sql_ids=[r["fact_id"] for r in selected]
            sql_ms=1000*(time.perf_counter()-t0)
            variants = {"B0_SQL_CONTEXT":(sql_ids,{},sql_ms,"Q0")}
            per_query_trace=[]
            for vi, variant in enumerate(("Q0","Q1","Q2")):
                text=normalize_query(query,variant)
                started=time.perf_counter()
                raw_bm=bm25.score(text)
                bm=sorted((r["fact_id"] for r,s in zip(records,raw_bm) if s>0 and r["fact_id"] in eligible),key=lambda fid:(-raw_bm[list(by_id).index(fid)],fid))
                bm_ms=1000*(time.perf_counter()-started)
                started=time.perf_counter()
                # Qdrant prefilters crop, then the shared strict metadata gate is applied.
                response=client.query_points(name,query=qvectors[qi*3+vi].tolist(),query_filter=qm.Filter(must=[qm.FieldCondition(key="crop_id",match=qm.MatchValue(value=query["crop_id"]))]),limit=min(30,len(records)),with_payload=True)
                dense_raw=[p.payload["fact_id"] for p in response.points]
                dense=[fid for fid in dense_raw if fid in eligible]
                dense_ms=1000*(time.perf_counter()-started)
                hybrid, rr_scores=rrf([bm[:30],dense])
                if variant=="Q0":
                    variants["B1_BM25"]=(bm,dict(zip(by_id,raw_bm)),bm_ms,variant)
                    variants["B2_E5_QDRANT"]=(dense,{p.payload["fact_id"]:p.score for p in response.points},dense_ms,variant)
                    variants["B3_HYBRID_RRF"]=(hybrid,rr_scores,bm_ms+dense_ms,variant)
                else:
                    variants["B4_HYBRID_"+variant]=(hybrid,rr_scores,bm_ms+dense_ms,variant)
                per_query_trace.append({"variant":variant,"query":text,"query_hash":digest(text),"bm25_top30_before_filter":[{"fact_id":r["fact_id"],"score":s,"filter_reason":decisions[r["fact_id"]]} for r,s in sorted(zip(records,raw_bm),key=lambda z:-z[1])[:30]],
                    "dense_top30_before_postfilter":[{"fact_id":p.payload["fact_id"],"score":p.score,"filter_reason":decisions[p.payload["fact_id"]]} for p in response.points],"rrf_top30":hybrid[:30]})
            pool=set()
            for baseline,(ranking,scores,latency,variant) in variants.items():
                result={"qid":query["qid"],"split":query["split"],"family_id":query["family_id"],"crop_id":query["crop_id"],"intent":query["intent"],"mode":mode,"baseline":baseline,"variant":variant,"corpus_sha256":corpus_hash,
                    "ranked_fact_ids":ranking[:30],"raw_scores":[scores.get(fid) for fid in ranking[:30]],"ranking_latency_ms":latency,
                    "amortized_embedding_ms":0 if baseline in {"B0_SQL_CONTEXT","B1_BM25"} else embedding_ms,"metric_status":"NOT_EVALUATED_NO_INDEPENDENT_QRELS"}
                results.append(result)
                pool.update(ranking[:30])
            # Blind order: no method, score or rank in the annotation sheet.
            for fid in sorted(pool,key=lambda fid:digest({"qid":query["qid"],"id":fid,"seed":20261122})):
                rec=by_id[fid]
                candidate_pack.append({"qid":query["qid"],"split":query["split"],"family_id":query["family_id"],"question":query["question"],"mode":mode,
                    "fact_id":fid,"evidence_id":rec["evidence_id"],"source_version_id":rec["source_version_id"],"source_hash":rec["content_hash"],
                    "statement":rec["statement"],"source_title":rec["source_title"],"source_url":rec["source_url"],"locator":rec["locator"],"grade":None,"answerable":None,"reviewer_id":None,"reviewed_at":None,"rationale":None})
            trace.append({"qid":query["qid"],"mode":mode,"corpus_sha256":corpus_hash,"eligible_count":len(eligible),"all_filter_decisions":decisions,"queries":per_query_trace,"sql_context_ids":sql_ids,"sql_context_scope":"Actual explanation_records rule selector; no weather/stage care cards, not a lexical SQL ranker"})
            old=enrich_weather_query(query["question"])
            augmentation.append({"qid":query["qid"],"mode":mode,"split":query["split"],"as_is_adds_soil_anchor":"soil moisture" in old,
                "as_is_query":old,"experimental_query":normalize_query(query,"Q2"),"status":"MECHANICAL_DIFF_NOT_RELEVANCE_GAIN"})
        print(dumps({"stage":"retrieval","mode":mode,"queries":len(queries),"records":len(records),"collection":name}),flush=True)
    jsonl(run / "ranked_results.jsonl", results)
    jsonl(run / "trace.jsonl", trace)
    table(out / "rag_benchmark/dataset/annotation_pack.csv",candidate_pack)
    table(run / "augmentation_audit.csv",augmentation)
    for mode in ("reference","published"):
        for baseline in sorted({r["baseline"] for r in results}):
            subset=[r for r in results if r["mode"]==mode and r["baseline"]==baseline]
            latency=[r["ranking_latency_ms"] for r in subset]
            performance.append({"run_id":run_id,"mode":mode,"baseline":baseline,"cohort":"same 300 unannotated queries per mode",
                "queries":len(subset),"nonempty_results":sum(bool(r["ranked_fact_ids"]) for r in subset),"ranking_p50_ms":float(np.percentile(latency,50)),"ranking_p95_ms":float(np.percentile(latency,95)),
                "Hit@5":None,"Recall@5":None,"MRR@5":None,"nDCG@5":None,"status":"NOT_EVALUATED_NO_INDEPENDENT_QRELS"})
    table(out / "rag_benchmark/metrics_by_run.csv",performance)
    table(out / "rag_benchmark/ablation_summary.csv",[{"variant":v,"scope":"same corpus within mode","quality":None,"status":"TECHNICAL_EXECUTED_QUALITY_NOT_EVALUATED"} for v in ("Q0","Q1","Q2")]+[{"variant":v,"scope":"independent labels/cache required","quality":None,"status":"NOT_RUN"} for v in ("Q3_HISTORY_REWRITE","Q4_LLM_EXPANSION","B5_CROSS_ENCODER")])
    table(out / "rag_benchmark/paired_bootstrap.csv",[{"metric":"paired family bootstrap CI","value":None,"status":"NOT_EVALUATED","reason":"No independent qrels; no quality effect size or CI can be estimated."}])
    after={name:client.count(name,exact=True).count for name in active_before}
    assert after==active_before, "Original collection counts changed"
    write(run / "config.json",{"run_id":run_id,"seed":20261122,"no_soil_model_input":True,"BM25":{"k1":1.2,"b":.75,"tokenization":"accent-folded Unicode word tokens"},"RRF":{"constant":60},"candidates":30,"reported_k":[1,3,5,10],"embedding":identity,"original_collection_counts_before":active_before,"original_collection_counts_after":after,"test_selection":False,"human_labels":False})
    write(run / "metrics.json",{"status":"NOT_EVALUATED","reason":"300 seed queries all answerable=null; no fabricated relevance/human scores","technical_executions":len(results)})
    write(run / "COMPLETE.json",{"status":"TECHNICAL_EXECUTED_NOT_SCIENTIFICALLY_VALIDATED","results":len(results),"trace_count":len(trace),"annotation_candidates":len(candidate_pack)})


def diagnostics(root,out,cache,run_id,source_run):
    """Offline N ablations and exact child-parent context expansion, no LLM gold."""
    from transformers import AutoTokenizer
    run=out/"rag_benchmark/runs"/run_id
    run.mkdir(parents=True,exist_ok=False)
    original=out/"rag_benchmark/runs"/source_run
    rankings=read_rows(original/"ranked_results.jsonl")
    lookup={(r["mode"],r["qid"],r["baseline"]):r for r in rankings}
    n_trials=[]
    for row in rankings:
        if row["baseline"]!="B1_BM25" or row["split"]!="development":
            continue
        dense=lookup[row["mode"],row["qid"],"B2_E5_QDRANT"]
        for n in (10,20,30):
            fused,scores=rrf([row["ranked_fact_ids"][:n],dense["ranked_fact_ids"][:n]])
            n_trials.append({"qid":row["qid"],"mode":row["mode"],"split":"development","N":n,"ranked_fact_ids":fused,"scores":scores,"corpus_sha256":row["corpus_sha256"],"quality":"NOT_EVALUATED_NO_INDEPENDENT_QRELS"})
    jsonl(run/"candidate_N_trials.jsonl",n_trials)
    table(run/"candidate_N_comparison.csv",[{"mode":mode,"N":n,"queries":len(group),"nonempty":sum(bool(r["ranked_fact_ids"]) for r in group),"mean_returned":sum(len(r["ranked_fact_ids"]) for r in group)/len(group),"Recall@5":None,"status":"TECHNICAL_EXECUTED_NOT_SELECTED"} for mode in ("reference","published") for n in (10,20,30) if (group:=[r for r in n_trials if r["mode"]==mode and r["N"]==n])])
    revision=json.loads((original/"embedding_identity.json").read_text(encoding="utf-8"))["revision"]
    tokenizer=AutoTokenizer.from_pretrained("/home/app/.cache/huggingface/hub/models--intfloat--multilingual-e5-base/snapshots/"+revision,local_files_only=True)
    profiles=cache/"profiles"/source_run
    blocks=read_rows((profiles if profiles.exists() else cache)/"C1_structural_blocks.jsonl")
    byhash={}
    normalized=lambda s:re.sub(r"\s+"," ",s.casefold()).strip()
    for index,block in enumerate(blocks):
        byhash.setdefault(block["source_hash"],[]).append((index,block,normalized(block["text"])))
    allowed=set(json.loads((original/"reference_corpus.json").read_text(encoding="utf-8"))["fact_ids"])
    records=[r for r in read_rows(cache/"reference_records.jsonl") if r["fact_id"] in allowed]
    evidence={r["evidence_id"]:r for r in records}
    mapping=[]
    contexts={}
    for eid,record in evidence.items():
        matches=[(i,b) for i,b,text in byhash.get(record["content_hash"],[]) if normalized(record["statement"]) in text]
        locator=record["locator"]
        page=locator.get("pdf_page_zero_based")
        if isinstance(page,int):
            matches=[(i,b) for i,b in matches if b["locator"].get("page_zero_based")==page]
        unique={digest(b["text"].encode()):(i,b) for i,b in matches}
        reason="EXACT_SINGLE_PARENT" if len(unique)==1 else "AMBIGUOUS_PARENT" if unique else "NO_EXACT_PARENT"
        parent=next(iter(unique.values()))[1] if len(unique)==1 else None
        text=parent["text"] if parent else record["statement"]
        length=len(tokenizer("passage: "+text,truncation=False)["input_ids"])
        if parent and length>512:
            reason="PARENT_OVER_TOKEN_BUDGET";parent=None;text=record["statement"]
        if parent and re.search(r"\bdat\b|soil|root.zone|lich su tuoi",fold(text)):
            reason="PARENT_EXCLUDED_SOIL_CONTEXT";parent=None;text=record["statement"]
        child_soil=bool(re.search(r"\bdat\b|soil|root.zone|lich su tuoi",fold(record["statement"])))
        if child_soil:
            reason="CHILD_EXCLUDED_SOIL_CONTEXT";text=None;parent=None
        contexts[eid]={"text":text,"locator":parent["locator"] if parent else record["locator"],"source_version_id":record["source_version_id"],"source_hash":record["content_hash"],"original_evidence_statement":record["statement"],"reason":reason}
        mapping.append({"evidence_id":eid,"source_version_id":record["source_version_id"],"exact_parent_candidates":len(unique),"parent_used":parent is not None,"reason":reason,"child_tokens":len(tokenizer("passage: "+record["statement"])["input_ids"]),"context_tokens":len(tokenizer("passage: "+text)["input_ids"]) if text else None,"mapping_status":"DETERMINISTIC_SUBSTRING_NOT_HUMAN_SEMANTIC_GOLD"})
    table(run/"child_parent_mapping.csv",mapping)
    jsonl(cache/(run_id+"_parent_contexts.jsonl"),[{"evidence_id":eid,**context} for eid,context in contexts.items()])
    byfid={r["fact_id"]:r for r in records}
    expanded=[]
    for row in rankings:
        if row["mode"]!="reference" or row["baseline"]!="B2_E5_QDRANT":
            continue
        chosen=[];seen=set()
        for fid in row["ranked_fact_ids"][:5]:
            eid=byfid[fid]["evidence_id"]
            if eid in seen:
                continue
            seen.add(eid)
            context=contexts[eid]
            chosen.append({"fact_id":fid,"evidence_id":eid,"context_sha256":digest(context),"reason":context["reason"],"context_available":context["text"] is not None})
        expanded.append({"qid":row["qid"],"split":row["split"],"corpus_sha256":row["corpus_sha256"],"child_ranking_unchanged":True,"top5_contexts":chosen,"status":"OFFLINE_CONTEXT_EXPANSION_NOT_GENERATION_OR_QUALITY_EVALUATION"})
    jsonl(run/"parent_child_context_trace.jsonl",expanded)
    write(run/"config.json",{"run_id":run_id,"source_run":source_run,"seed":20261122,"N_trials":[10,20,30],"N_selection":False,"parent_max_tokens":512,"mapping":"unique exact substring, same source hash and exact PDF page when available","soil_context_excluded":True,"model_download":False,"Qdrant_writes":False})
    write(run/"COMPLETE.json",{"candidate_N_trials":len(n_trials),"evidence_mappings":len(mapping),"parent_used":sum(r["parent_used"] for r in mapping),"context_replays":len(expanded),"status":"TECHNICAL_EXECUTED_HUMAN_MAPPING_QUALITY_NOT_EVALUATED"})
    print(dumps(json.loads((run/"COMPLETE.json").read_text(encoding="utf-8"))),flush=True)


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument("--root",type=Path,default=Path("/research"))
    parser.add_argument("--out",type=Path,default=Path("/research/reports"))
    parser.add_argument("--cache",type=Path,default=Path("/research/.runtime/rag_research/run_20261122_v2"))
    parser.add_argument("--run-id",default="technical_20261122_v2_no_soil")
    parser.add_argument("--stage",choices=["retrieval","diagnostics"],default="retrieval")
    parser.add_argument("--source-run",default="technical_20261122_v2_no_soil")
    args=parser.parse_args()
    if args.stage=="retrieval":
        retrieval(args.root,args.out,args.cache,args.run_id)
    else:
        diagnostics(args.root,args.out,args.cache,args.run_id,args.source_run)


if __name__=="__main__":
    main()
