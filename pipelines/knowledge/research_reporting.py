"""Rebuild Agricultural RAG research tables, 300-DPI figures and manifests.

Consumes locked real artifacts only. Does not contact providers or services.
"""
from __future__ import annotations
import argparse
import ast
from collections import Counter
import csv
from datetime import datetime,timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import textwrap
import unicodedata

from research_audit import digest,dumps,jsonl,table,write


def rows(path):
    return [json.loads(s) for s in Path(path).read_text(encoding="utf-8").splitlines() if s.strip()]


def csvrows(path):
    return list(csv.DictReader(Path(path).open(encoding="utf-8-sig")))


def markdown(path,text):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(text.strip()+"\n",encoding="utf-8")


def build(root,cache,report_id):
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    reports=root/"reports"
    audit=reports/"rag_audit"
    benchmark=reports/"rag_benchmark"
    # Final corrected snapshot has its own immutable run directory.
    final=audit/"runs/audit_20261122_v3"
    counts=json.loads((final/"baseline_counts.json").read_text(encoding="utf-8"))
    inventory=json.loads((final/"source_inventory.json").read_text(encoding="utf-8"))
    evidence=csvrows(final/"lineage_diagnostics.csv")
    tables=json.loads((cache/"tables.json").read_text(encoding="utf-8"))
    report=benchmark/"report_runs"/report_id
    report.mkdir(parents=True,exist_ok=False)
    write(report/"config.json",{"report_id":report_id,"date_client":"2026-11-22","timezone":"Asia/Saigon","seed":20261122,"dpi":300,"audit_input":str(final.relative_to(root)),"cache_input":str(cache.relative_to(root)),"training":False,"human_labels":False})
    # Root CSVs are the final audit interface; retain the earlier partial harness outputs.
    archive=report/"previous_audit_interface"
    archive.mkdir()
    for name in ("baseline_counts.json","source_inventory.json","source_inventory.csv","extraction_qc.csv","coverage_heatmap.csv","lineage_diagnostics.csv","component_evidence.csv","code_identity.json","environment.json","prompt_registry.json"):
        if (audit/name).exists():
            shutil.copyfile(audit/name,archive/name)
        shutil.copyfile(final/name,audit/name)
    latest_source=audit/"runs/source_20261122_v4"
    for name in ("component_evidence.csv","code_identity.json"):
        if (latest_source/name).exists():
            shutil.copyfile(latest_source/name,audit/name)
    # Coverage explicitly includes the two published crops with zero records.
    coverage=csvrows(final/"coverage_heatmap.csv")
    assert len(coverage)==10 and {r["crop_id"] for r in coverage}=={"cai_xanh","xa_lach","rau_muong","ngo","cai_cuc"}
    sources={r["source_id"]:r for r in tables["agro_sources"]}
    versions={r["source_version_id"]:r for r in tables["agro_source_versions"]}
    evidence_by_id={r["evidence_id"]:r for r in tables["agro_evidence"]}
    planning=ast.parse((final/"sources/runtime/backend/app/services/agronomy/planning.py").read_text(encoding="utf-8"))
    policy=next(ast.literal_eval(n.value) for n in planning.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="POLICY" for t in n.targets))
    write(audit/"planning_policy_inventory.json",{"origin":"AS_IS_RUNTIME_SOURCE","agronomic_gold":False,"policy":policy,"interpretation":"Scheduling heuristics already in code; this research does not invent or validate agronomic thresholds."})
    detailed=[]
    normalized=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t).casefold()).strip()
    for check in evidence:
        ev=evidence_by_id[check["evidence_id"]]
        version=versions[ev["source_version_id"]]
        parts=json.loads((cache/"extracted"/(ev["source_version_id"]+".json")).read_text(encoding="utf-8"))
        match_parts=[p["locator"] for p in parts if normalized(ev["statement"]) in normalized(p["text"])]
        old=check["exact_snapshot_match"]=="True"
        taxonomy="REJECT" if ev["review_status"] in {"REJECTED","SUPERSEDED"} else "KEEP" if old else "RESEGMENT" if match_parts else "MISSING_EVIDENCE"
        detailed.append({**check,"source_id":version["source_id"],"source_hash":version["content_hash"],"statement_found_elsewhere_in_generic_extraction":bool(match_parts),"matching_generic_parts":match_parts,
            "taxonomy":taxonomy,"severity":"REVIEW_REQUIRED" if not old else "INFO","interpretation":"Verifier passed" if old else "Statement found, locator or strict verifier requires review" if match_parts else "No exact substring in generic extraction; could be table/paraphrase/extraction/locator issue, not proof source lacks claim"})
    table(audit/"lineage_diagnostics_detailed.csv",detailed)
    table(audit/"source_rights.csv",[{"source_id":r["source_id"],"crop_id":r["crop_id"],"source_status":r["lifecycle_status"],"rights_status":(r["source_metadata"].get("rights_inspection") or {}).get("status","UNVERIFIED"),"license_notes":r["source_metadata"].get("license_notes"),"rights_evidence":r["source_metadata"].get("rights_inspection"),"publication_year":r["source_metadata"].get("publication_year"),"publication_year_status":"VERIFIED_METADATA" if r["source_metadata"].get("publication_year") else "NOT_AVAILABLE","public_redistribution":"NOT_APPROVED_BY_THIS_RESEARCH_RUN"} for r in sources.values()])
    technical=benchmark/"runs/technical_20261122_v2_no_soil"
    rankings=rows(technical/"ranked_results.jsonl")
    queries=rows(benchmark/"dataset/queries_v1.jsonl")
    byqid={q["qid"]:q for q in queries}
    annotation=csvrows(benchmark/"dataset/annotation_pack.csv")
    from research_benchmark import excluded_soil_text
    checks={"unique_execution_identity":len({(r["qid"],r["mode"],r["baseline"]) for r in rankings})==len(rankings),"primary_results":len(rankings),"queries":len(queries),"all_labels_null":all(q["answerability"] is None for q in queries)}
    for mode in ("reference","published"):
        allowed=set(json.loads((technical/(mode+"_corpus.json")).read_text(encoding="utf-8"))["fact_ids"])
        selected=[r for r in rows(cache/(mode+"_records.jsonl")) if r["fact_id"] in allowed]
        checks[mode+"_soil_passages_in_model_input"]=sum(excluded_soil_text(r["statement"]) for r in selected)
        assert checks[mode+"_soil_passages_in_model_input"]==0
    assert checks["unique_execution_identity"] and checks["all_labels_null"]
    for mode in ("reference","published"):
        corpus=json.loads((technical/(mode+"_corpus.json")).read_text(encoding="utf-8"))
        jsonl(benchmark/"dataset"/("qrels_"+mode+"_v1.jsonl"),[{"qid":q["qid"],"crop_id":q["crop_id"],"question":q["question"],"family_id":q["family_id"],"split":q["split"],"mode":mode,"answerable":None,"grades":{},"gold_evidence_ids":None,"source_revision":corpus["corpus_sha256"],"reviewer_id":None,"reviewed_at":None,"annotation_method":None,"rationale":None} for q in queries])
        for baseline in sorted({r["baseline"] for r in rankings}):
            jsonl(technical/"scorer_inputs"/(mode+"_"+baseline+".jsonl"),[r for r in rankings if r["mode"]==mode and r["baseline"]==baseline])
    score=subprocess.run([sys.executable,str(root/"pipelines/knowledge/research_scoring.py"),"--qrels",str(benchmark/"dataset/qrels_reference_v1.jsonl"),"--runs",str(technical/"scorer_inputs/reference_B2_E5_QDRANT.jsonl"),"--corpus",str(technical/"reference_corpus.json"),"--output",str(benchmark/"scoring_status.json")],capture_output=True,text=True,encoding="utf-8")
    assert score.returncode==2,"All-null qrels must be refused"
    legacy=subprocess.run([sys.executable,str(root/"agro_rag_complete_research/score_retrieval.py"),"--qrels",str(root/"agro_rag_complete_research/rag_qrels_template.jsonl"),"--runs",str(technical/"scorer_inputs/reference_B2_E5_QDRANT.jsonl")],capture_output=True,text=True,encoding="utf-8")
    write(report/"scorer_refusal_log.json",{"strict_returncode":score.returncode,"packaged_returncode":legacy.returncode,"packaged_stdout":legacy.stdout,"packaged_stderr":legacy.stderr})
    assert legacy.returncode!=0 and "No annotated qrels" in legacy.stderr
    catalog=[]
    for mode in ("reference","published"):
        allowed=set(json.loads((technical/(mode+"_corpus.json")).read_text(encoding="utf-8"))["fact_ids"])
        records=[r for r in rows(cache/(mode+"_records.jsonl")) if r["fact_id"] in allowed]
        catalog.extend({"mode":mode,"fact_id":r["fact_id"],"evidence_id":r["evidence_id"],"crop_id":r["crop_id"],"source_version_id":r["source_version_id"],"source_hash":r["content_hash"],"statement":r["statement"],"source_title":r["source_title"],"source_url":r["source_url"],"locator":r["locator"],"review_status":r["review_status"],"verification_status":r["verification_status"]} for r in records)
    table(benchmark/"dataset/corpus_catalog.csv",catalog)
    topic=Counter((r["crop_id"],r["record_kind"]) for r in rows(cache/"reference_records.jsonl"))
    table(audit/"coverage_by_topic.csv",[{"mode":"reference","crop_id":crop,"record_kind":kind,"count":n,"interpretation":"Rule taxonomy counts, not human knowledge coverage"} for (crop,kind),n in topic.items()])
    # Existing active-vector compatibility is measured, not inferred from model name.
    active=json.loads((cache/"active_qdrant_points.json").read_text(encoding="utf-8"))
    published=sorted(rows(cache/"published_records.jsonl"),key=lambda r:r["fact_id"])
    vector=np.load(root/".runtime/rag_research/run_20261122_v2/technical_20261122_v1_published_vectors.npy")
    byfid={r["fact_id"]:v for r,v in zip(published,vector)}
    consistency=[]
    for p in active:
        for fid in p["payload"].get("fact_ids",[]):
            a=np.asarray(p["vector"])
            b=byfid.get(fid)
            consistency.append({"point_id":p["id"],"fact_id":fid,"dimension":len(a),"active_norm":float(np.linalg.norm(a)),"fresh_revision":json.loads((technical/"embedding_identity.json").read_text(encoding="utf-8"))["revision"],"cosine_to_fresh":float(a@b/(np.linalg.norm(a)*np.linalg.norm(b))) if b is not None else None,"historical_revision":"NOT_AVAILABLE_NO_INGEST_REVISION_LOG"})
    table(audit/"embedding_index_consistency.csv",consistency)
    genroot=benchmark/"llm_generation"
    genrun=genroot/"runs/generation_20261122_v1"
    generation=rows(genrun/"generation_results.jsonl")
    for case in {r["case_id"] for r in generation}:
        assert len({r["context_sha256"] for r in generation if r["case_id"]==case})==1
    checks["generation_same_context_hash_across_variants"]=True
    write(benchmark/"validation_checks.json",checks)
    attempts=rows(genrun/"provider_trace.jsonl")
    e2e=rows(genrun/"end_to_end_results.jsonl")
    packets=rows(genroot/"fixed_cases.jsonl")
    from research_benchmark import tokens
    exposures=[]
    for case in packets:
        for query in queries:
            if Counter(tokens(case["input"]["question"]))==Counter(tokens(query["question"])):
                exposures.append({"engineering_case_id":case["case_id"],"mode":case["mode"],"seed_qid":query["qid"],"family_id":query["family_id"],"seed_split":query["split"],"method":"EXACT_LEXICAL_TOKEN_MULTISET_IGNORING_ORDER","status":"ENGINEERING_EXPOSED_NOT_AN_INDEPENDENT_UNSEEN_QUALITY_TEST"})
    table(benchmark/"test_exposure_audit.csv",exposures,fields=["engineering_case_id","mode","seed_qid","family_id","seed_split","method","status"])
    token_rows=[]
    for attempt in attempts:
        usage=attempt.get("response",{}).get("usage") or {}
        token_rows.append({"case_id":attempt["case_id"],"variant":attempt["variant"],"requested_model":attempt["requested_model"],"actual_model":attempt.get("response",{}).get("model"),"status":attempt["status"],"input_tokens":usage.get("total_input_tokens"),"output_tokens":usage.get("total_output_tokens"),"cached_tokens":usage.get("total_cached_tokens"),"total_tokens":usage.get("total_tokens"),"latency_ms":attempt["latency_ms"],"input_sha256":digest(attempt["request"]["input"].encode())})
    table(genroot/"provider_metrics.csv",token_rows)
    human=rows(genroot/"human_review.jsonl")
    table(genroot/"human_review.csv",[{"review_id":r["review_id"],"case_id":r["case_id"],"question":r["question"],"answer":r["generated_answer"],"context_sha256":r["context_sha256"],"reviewer_id":None,"reviewed_at":None,**r["rubric"],"critical_errors":None,"atomic_claim_support":None,"status":"UNANNOTATED"} for r in human])
    # Mechanical per-query scope checks are separate from semantic relevance.
    facts={r["fact_id"]:r for r in tables["agro_facts"]}
    scope=[]
    for r in rankings:
        for k in (1,3,5,10):
            selected=r["ranked_fact_ids"][:k]
            scope.append({"qid":r["qid"],"split":r["split"],"mode":r["mode"],"baseline":r["baseline"],"crop_id":r["crop_id"],"intent":r["intent"],"k":k,"returned":len(selected),"wrong_crop":sum(facts[f]["crop_id"]!=r["crop_id"] for f in selected),"rejected":sum(facts[f]["review_status"] in {"REJECTED","SUPERSEDED"} for f in selected),"status":"MECHANICAL_SCOPE_ONLY"})
    table(benchmark/"scope_checks.csv",scope)
    table(benchmark/"ablation_summary.csv",[
        {"variant":v,"technical_executions":n,"quality":None,"status":s,"cohort":c}
        for v,n,s,c in [
            ("Q0/Q1/Q2",3600,"PRIMARY_TECHNICAL_EXECUTED","300 queries x 6 baselines x 2 clean corpora"),
            ("N=10/20/30",360,"TECHNICAL_EXECUTED_NOT_SELECTED","DEV only, same frozen primary ranks"),
            ("C3_PARENT_CONTEXT",300,"EXPERIMENTAL_CONTEXT_REPLAY","same clean C0 reference child ranks; human mapping unavailable"),
            ("Q3_HISTORY_REWRITE",6,"MECHANICAL_BEFORE_AFTER_REPLAY","owned DEV followups, frozen Weather; relevance unlabelled"),
            ("B5_CROSS_ENCODER",None,"NOT_RUN","no deployed cached reranker or validation gold"),
            ("Q4_LLM_EXPANSION",None,"NOT_RUN","no validation gold"),
            ("P3/P4",None,"NOT_RUN","no independent prompt validation labels")]])
    table(benchmark/"query_strata.csv",[{"split":s,"crop_id":c,"intent":i,"age_basis":a,"count":n} for (s,c,i,a),n in Counter((q["split"],q["crop_id"],q["intent"],q["age_basis"]) for q in queries).items()])
    table(benchmark/"e2e_comparison.csv",[{"mode":m,"baseline":b,"cases":len(group),"selected_action_count":sum(len(r["result"]["agronomic_advisory"].get("selected_care_actions",[])) for r in group),"citation_count":sum(len(r["result"]["agronomic_advisory"].get("evidence",[])) for r in group),"latency_p50_ms":float(np.percentile([r["latency_ms"] for r in group],50)),"correctness":None,"status":"TECHNICAL_REPLAY_NO_HUMAN_GOLD"} for m in ("reference","published") for b in ("full_engine","weather_only","rag_only") if (group:=[r for r in e2e if r["mode"]==m and r["baseline"]==b])])
    processing=[{"metric":"source_version_hash_match","numerator":counts["raw_hash_matches"],"denominator":counts["object_count"],"unit":"versions","status":"VERIFIED"},
        {"metric":"strict_statement_locator_verifier_pass","numerator":counts["exact_evidence_matches"],"denominator":len(evidence),"unit":"evidence","status":"VERIFIED_NOT_SEMANTIC_RECALL"},
        {"metric":"source_extraction_executed","numerator":sum(r["extraction_status"]=="EXTRACTED" for r in inventory),"denominator":len(inventory),"unit":"versions","status":"VERIFIED_NOT_COMPLETENESS"},
        {"metric":"independent_qrels_annotated","numerator":0,"denominator":300,"unit":"queries","status":"VERIFIED"},
        {"metric":"retrieval_executions","numerator":len(rankings),"denominator":len(rankings),"unit":"query_config_mode_executions","status":"VERIFIED"},
        {"metric":"generation_provider_responses","numerator":sum(r["status"]=="RESPONDED" for r in attempts),"denominator":len(attempts),"unit":"provider_attempts","status":"VERIFIED"},
        {"metric":"human_generation_reviews","numerator":0,"denominator":len(generation),"unit":"answers","status":"VERIFIED"}]
    table(benchmark/"processing_metrics.csv",processing)
    dictionary=[{"metric":name,"formula":formula,"unit":unit,"direction":direction,"aggregation":aggregation,"status":status} for name,formula,unit,direction,aggregation,status in [
        ("Hit@k","I(any retrieved relevant ID in top k)","1","higher","mean annotated answerable queries","NOT_EVALUATED"),
        ("Recall@k","relevant retrieved / all independently identified relevant IDs","1","higher","mean annotated answerable queries; missing gold excluded","NOT_EVALUATED"),
        ("Precision@k","relevant retrieved / k","1","higher","fixed-k denominator even if fewer returned","NOT_EVALUATED"),
        ("MRR@k","1/rank(first relevant); 0 if none","1","higher","mean annotated answerable queries","NOT_EVALUATED"),
        ("nDCG@k","sum((2^grade-1)/log2(rank+1)) / ideal DCG","1","higher","independent grades 0..3, same corpus","NOT_EVALUATED"),
        ("ranking_latency_p50/p95","empirical percentile(rank execution elapsed)","ms","lower","all 300 queries per baseline and mode; excludes embedding/index","VERIFIED"),
        ("provider_latency","wall time request/retries/output validation","ms","lower","DEV case/prompt","VERIFIED"),
        ("gate_acceptance","accepted responses / attempted cases","1","descriptive","same 7 DEV contexts, no human quality claim","VERIFIED"),
        ("strict_snapshot_match","verifier passes / evidence checked","1","descriptive","not extraction/knowledge recall","VERIFIED"),
        ("human_rubric","independent reviewer rating 0..4","score","higher","8 axes; claim/source support separately annotated","NOT_EVALUATED")]]
    table(benchmark/"metric_dictionary.csv",dictionary)
    limitations=[{"component":c,"status":s,"reason":r} for c,s,r in [
        ("Independent gold","BLOCKED","300 seeds UNANNOTATED; relevance, answerability, CI, agreement and human quality unavailable"),
        ("Rights","BLOCKED_FOR_PUBLICATION","47 sources have license notes; four explicit UNVERIFIED rights inspections; this run grants no reuse/publication rights"),
        ("C1","PARTIAL","PDF text blocks do not reconstruct scientific tables; full-source blocks only profiled, not indexed"),
        ("C3","EXPERIMENTAL","151/184 clean-corpus evidence get unique exact parent within token/scope constraints, 300 offline context expansions; no independent human mapping or parent index quality"),
        ("C2","VERIFIED_NO_CHANGE","All C0 excerpts below 128 tokens; nine window settings produce identical segments"),
        ("B0 SQL adapter","EXPERIMENTAL","Actual explanation_records rule selector over common eligible corpus; stage/care weather context omitted. Not full Chat ranking or lexical SQL search"),
        ("Dense threshold","EXPERIMENTAL","Research cosine candidates have no production score cutoff; shared strict metadata filters, N=30"),
        ("N/k tuning","TECHNICAL_ONLY","N=10/20/30: 360 DEV fusion trials from frozen ranks; k=1/3/5/10 scope checks. No quality selection without gold"),
        ("Cross encoder/Q4/P3/P4","NOT_RUN","No independent validation labels; reranker not already deployed. No model downloads performed"),
        ("Q3/multi-turn","REPAIR_CANDIDATE","6 real resolver/engine replays; age homograph can inject watering intent. Isolated staging repair replayed, not deployed; retrieval quality unlabelled"),
        ("Seeds","PARTIAL","All 300 use DAS; no DAT/DAC/multiturn gold. DAC/midnight/missing/security engineering probes are separate"),
        ("Live source HTTP","NOT_AVAILABLE","Snapshot bytes/URL syntax verified; no fresh HTTP availability or rights grant inferred"),
        ("Hardware/cost","PARTIAL","CPU E5 four threads and package versions logged; no controlled resource monitor or billing measurement. Provider defaults not known decoding values"),
        ("Generation sample","EXPERIMENTAL","7 DEV contexts include one security probe, one draw/prompt. No quality inference, CI or significance from these gate rates"),
        ("E2E","PARTIAL","69 in-memory real-Weather replays; not HTTP authentication/UI/persistence or live weather accuracy. No field agronomic validation"),
        ("Published provenance","REPAIR_CANDIDATE","12/14 PUBLISHED evidence fail strict reference snapshot verifier; status approval is not a fresh exact excerpt/locator proof"),
        ("QC failed trials","FAILED_RETAINED","Initial import failure, then bad extraction adapter/crop CSV iteration retained. Corrected final audit v3 supersedes them"),
        ("Regression container","NOT_AVAILABLE","Backend image lacks pytest; 305 existing RAG regressions executed successfully on host, environment recorded separately"),
        ("Historical harness snapshots","PARTIAL","Runtime app source and exact provider inputs/outputs locked; generation harness later received additive staging validation command. No claim that old whole-file hash was captured before execution")]]
    limitations.append({"component":"Superseded retrieval v1","status":"SUPERSEDED_FOR_ADVISORY_USE","reason":"As-is type gate admitted 23 reference and 2 published passages mentioning soil; retained for audit. Primary v2 excludes them before embedding, with common corpus for all baselines."})
    limitations.append({"component":"Confirmatory test exposure","status":"BLOCKED_FOR_UNSEEN_PROMPT_CLAIM","reason":"Engineering mustard15 question matches token multiset of seed RAG-001 / IRRIGATION-01 assigned to test. No quality test result was selected, but the current seed test is not a new unseen prompt/validator confirmation set. Freeze a new independently reviewed family holdout before confirmation; audit stored in test_exposure_audit.csv."})
    table(benchmark/"limitations.csv",limitations)
    table(benchmark/"errors_by_type.csv",[{"type":reason,"population":"21 provider responses","count":n,"interpretation":"validator outcome, not independently adjudicated agronomic error"} for reason,n in Counter(r["validator_reason"] for r in generation).items()]+[{"type":"STRICT_SNAPSHOT_VERIFIER_FAIL","population":"256 evidence","count":sum(r["exact_snapshot_match"]!="True" for r in evidence),"interpretation":"requires locator/extraction/content review"}])
    table(audit/"pipeline_component_audit.csv",component_rows(audit))
    figures=benchmark/"figures"
    figures.mkdir(exist_ok=True)
    figure_index=[]
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False})
    def save(fig,name,title,caption,source,split,model,top=.94):
        fig.suptitle(title,fontsize=13,fontweight="bold")
        width=max(90,int(fig.get_figwidth()*15))
        fig.text(.02,.072,textwrap.fill(f"Dataset: audit_v3 / seed_v1 / clean_v2 | Split: {split} | Model: {model}",width),fontsize=7.5,va="bottom")
        fig.text(.02,.015,textwrap.fill(caption,width),fontsize=8,va="bottom")
        fig.tight_layout(rect=(0,.16,1,top))
        fig.savefig(figures/(name+".png"),dpi=300,facecolor="white")
        plt.close(fig)
        figure_index.append({"file":"figures/"+name+".png","title":title,"caption":caption,"source_table":source,"split":split,"dataset_version":"audit_v3 / seed_v1","model_version":model,"dpi":300})
    crops=["cai_xanh","xa_lach","rau_muong","ngo","cai_cuc"]
    fig,ax=plt.subplots(figsize=(9,5))
    x=np.arange(5)
    for offset,mode,color in [(-.18,"reference","#236b8e"),(.18,"published","#d28b32")]:
        vals=[int(next(r["records"] for r in coverage if r["mode"]==mode and r["crop_id"]==crop)) for crop in crops]
        bars=ax.bar(x+offset,vals,.36,label=mode,color=color)
        ax.bar_label(bars)
    ax.set_xticks(x,crops);ax.set_ylabel("Eligible fact records (count)");ax.set_xlabel("Crop ID");ax.set_ylim(0,72);ax.legend()
    save(fig,"01_corpus_coverage","Actual eligible corpus by crop | audit v3","SQL snapshot 22/11/2026; separate corpora. Counts are not relevance or independent source counts.","../rag_audit/coverage_heatmap.csv","corpus census","NOT_AVAILABLE (data audit)")
    fig,ax=plt.subplots(figsize=(8,5))
    labels=["Strict verifier pass","Requires review"]
    bars=ax.bar(labels,[counts["exact_evidence_matches"],len(evidence)-counts["exact_evidence_matches"]],color=["#236b8e","#b94f45"])
    ax.bar_label(bars);ax.set_ylabel("Evidence records (count)");ax.set_xlabel("Statement + locator integrity check")
    save(fig,"02_evidence_integrity","Source integrity check | all 256 evidence","A failed strict match is not proof a claim is false; inspect lineage_diagnostics_detailed.csv. No human extraction recall.","../rag_audit/lineage_diagnostics.csv","all evidence","NOT_AVAILABLE (data audit)")
    chunk=rows(root/".runtime/rag_research/run_20261122_v2/profiles/technical_20261122_v2_no_soil/chunk_profiles.jsonl")
    lengths=[r["prefixed_tokens"] for r in chunk if r["variant"]=="C0"]
    fig,ax=plt.subplots(figsize=(8,5));ax.hist(lengths,bins=20,color="#236b8e",label=f"C0: {len(lengths)} unique evidence IDs")
    ax.set_xlabel("E5 tokens including passage prefix + special tokens (tokens)");ax.set_ylabel("Evidence segments (count)");ax.legend()
    save(fig,"03_c0_token_lengths","C0 segment lengths | no-soil research corpus","Revision d1287505; max length 512. All clean C0 segments fit all tested C2 windows; no truncation observed.","../rag_audit/chunk_stats.csv + locked chunk_profiles.jsonl","reference clean, 184 evidence","E5 d1287505")
    performance=csvrows(benchmark/"metrics_by_run.csv")
    fig,axes=plt.subplots(1,2,figsize=(12,5))
    for ax,mode in zip(axes,("reference","published")):
        group=[r for r in performance if r["mode"]==mode]
        ax.barh([r["baseline"].replace("B4_HYBRID_","B4_") for r in group],[float(r["ranking_p95_ms"]) for r in group],color="#236b8e",label="p95, 300 queries")
        ax.set_title(mode);ax.set_xlabel("Ranking latency (ms)")
    handles,labels=axes[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="upper center",bbox_to_anchor=(.5,.92),frameon=False)
    save(fig,"04_ranking_latency","Baseline technical latency | same queries within each corpus","Ranking only; excludes amortized E5 encoding and index build. Sequential DEV run, not a load test. Quality NOT_EVALUATED.","metrics_by_run.csv","all 300 seed queries / mode","E5 d1287505; SQL/BM25/RRF",top=.87)
    fig,ax=plt.subplots(figsize=(8,5))
    names=["G1 P0","G2 P1","G3 P2"]
    accepted=[sum(r["accepted"] for r in generation if r["variant"]==v) for v in ("G1_P0","G2_P1","G3_P2")]
    ax.bar(names,accepted,label="Accepted raw output",color="#236b8e")
    ax.bar(names,[7-a for a in accepted],bottom=accepted,label="Rejected; fallback served",color="#b94f45")
    ax.set_ylim(0,8);ax.set_ylabel("DEV contexts (count / 7)");ax.set_xlabel("Prompt + declared schema adapter")
    handles,labels=ax.get_legend_handles_labels()
    fig.legend(handles,labels,loc="upper center",bbox_to_anchor=(.5,.92),ncol=2,frameon=False)
    save(fig,"05_generation_gates","Mechanical generation gates | Gemini 3.1 flash lite","Same seven DEV contexts; one response/prompt/context. Acceptance is not human quality, faithfulness or statistical superiority.","llm_generation/deterministic_gates.csv","development_engineering, n=7","gemini-3.1-flash-lite",top=.87)
    probes=csvrows(genroot/"runs/validator_20261122_v1/validator_probes.csv")
    fig,ax=plt.subplots(figsize=(8,5));bars=ax.bar(["Current validator","Staging strict gate"],[sum(r["as_is_accepted"]=="True" for r in probes),sum(r["staging_accepted"]=="True" for r in probes)],color=["#b94f45","#236b8e"])
    ax.bar_label(bars);ax.set_ylim(0,8);ax.set_ylabel("Known contract violations accepted (count / 7)");ax.set_xlabel("Validator version (same controlled invalid outputs)")
    save(fig,"06_validator_regression","Contract counterexamples | current vs staging validator","Controlled mutations of actual DEV output, not expert labels or model error frequency. Staging repair was not deployed.","llm_generation/runs/validator_20261122_v1/validator_probes.csv","engineering probes, n=7","NOT_AVAILABLE (validator only)")
    kinds=sorted({kind for crop,kind in topic})
    matrix=np.array([[topic.get((crop,kind),0) for crop in crops] for kind in kinds])
    fig,ax=plt.subplots(figsize=(10,6))
    heat=ax.imshow(matrix,cmap="Blues",aspect="auto")
    ax.set_xticks(range(len(crops)),crops);ax.set_yticks(range(len(kinds)),kinds)
    ax.set_xlabel("Crop ID");ax.set_ylabel("Rule-derived record kind")
    for i in range(len(kinds)):
        for j in range(len(crops)):
            ax.text(j,i,str(matrix[i,j]),ha="center",va="center",color="white" if matrix[i,j]>matrix.max()/2 else "black")
    fig.colorbar(heat,ax=ax,label="Eligible reference fact records (count)")
    save(fig,"07_topic_record_counts","Actual record taxonomy | reference eligible corpus","As-is 252 records, before the 23-passage soil exclusion. Rule counts do not estimate knowledge coverage or semantic recall.","../rag_audit/coverage_by_topic.csv","as-is reference corpus census","NOT_AVAILABLE (data audit)")
    table(benchmark/"figure_index.csv",figure_index)
    # Each plot has a CSV source; copy small tables next to figures for export.
    figsource=report/"figure_sources";figsource.mkdir()
    for source in (audit/"coverage_heatmap.csv",audit/"lineage_diagnostics.csv",audit/"chunk_stats.csv",benchmark/"metrics_by_run.csv",genroot/"deterministic_gates.csv",genroot/"runs/validator_20261122_v1/validator_probes.csv"):
        shutil.copyfile(source,figsource/source.name)
    table(figsource/"c0_tokens.csv",[{"evidence_id":r["evidence_id"],"tokens":r["prefixed_tokens"]} for r in chunk if r["variant"]=="C0"])
    before=json.loads((audit/"protected_before_generation.json").read_text(encoding="utf-8"))
    after=json.loads((audit/"protected_final.json").read_text(encoding="utf-8"))
    protected={"rag_tables_identical":before["tables"]==after["tables"],"weather_full_sorted_row_hashes_identical":before["weather"]==after["weather"],"active_v2_payload_vectors_identical":before["active_v2_points_payload_vectors_unchanged"] and after["active_v2_points_payload_vectors_unchanged"],"weather":after["weather"]}
    assert all(protected[k] for k in ("rag_tables_identical","weather_full_sorted_row_hashes_identical","active_v2_payload_vectors_identical"))
    write(audit/"protected_comparison.json",protected)
    doc_reports(root,counts,inventory,detailed,rankings,generation,attempts,e2e,coverage,consistency,len(annotation))
    write(report/"environment.json",{"python":sys.version,"platform":platform.platform(),"role":"HOST_REPORT_AND_TEST_RUN_NOT_CONTAINER_EXPERIMENT_ENVIRONMENT","packages":dict(sorted((d.metadata["Name"],d.version) for d in importlib.metadata.distributions() if d.metadata["Name"]))})
    code=report/"sources";code.mkdir()
    for path in list((root/"pipelines/knowledge").glob("research_*.py"))+[root/"tests/test_rag_research.py"]:
        shutil.copyfile(path,code/path.name)
    git=subprocess.run(["git","rev-parse","HEAD"],cwd=root,capture_output=True,text=True)
    write(report/"git_identity.json",{"head":git.stdout.strip() if git.returncode==0 else None,"workspace_dirty":True,"identity_policy":"Source snapshots and SHA256 required; commit is not full workspace identity."})
    # Hash all research artifacts, excluding this manifest itself. Raw docs stay ignored.
    outputs=[]
    for base in (audit,benchmark):
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.name!="experiment_manifest.json":
                outputs.append({"path":str(path.relative_to(root)),"bytes":path.stat().st_size,"sha256":digest(path.read_bytes())})
    intermediate=[{"path":str(p.relative_to(root)),"bytes":p.stat().st_size,"sha256":digest(p.read_bytes())} for p in sorted(cache.rglob("*")) if p.is_file()]
    extra=root/".runtime/rag_research/run_20261122_v2"
    intermediate += [{"path":str(p.relative_to(root)),"bytes":p.stat().st_size,"sha256":digest(p.read_bytes())} for p in sorted(extra.glob("*")) if p.is_file()]
    intermediate += [{"path":str(p.relative_to(root)),"bytes":p.stat().st_size,"sha256":digest(p.read_bytes())} for p in sorted((extra/"profiles").rglob("*")) if p.is_file()]
    fixture=root/".runtime/reference_advisory/delivery/live_cases.json"
    intermediate.append({"path":str(fixture.relative_to(root)),"bytes":fixture.stat().st_size,"sha256":digest(fixture.read_bytes())})
    write(report/"experiment_manifest.json",{"report_id":report_id,"utc":datetime.now(timezone.utc).isoformat(),"status":"TECHNICAL_RESULTS_ANNOTATION_READY_NO_PROMOTION","files":outputs,"locked_intermediate":intermediate,"raw_source_publication":False,"active_release_change":False,"human_gold":False,"next_gate":"INDEPENDENT_HUMAN_LABELS_AND_RIGHTS_REVIEW"})
    print(dumps({"report":str(report),"figures":len(figure_index),"hashed_outputs":len(outputs),"intermediate_files":len(intermediate)}))


def component_rows(audit):
    index=csvrows(audit/"component_evidence.csv")
    mapping=[("PDF extraction","pipelines/knowledge/ingest.py","extract_parts","EXISTS","PyMuPDF text, OCR needed flag only"),
        ("HTML/DOCX/TXT","pipelines/knowledge/ingest.py","extract_parts","PARTIAL","DOCX paragraphs only; HTML flattened; no robust scientific table extraction"),
        ("V1 character chunks","pipelines/knowledge/ingest.py","chunk_parts","EXISTS","1000 characters / overlap 150, V1 frozen, not C0 V2"),
        ("V2 evidence segments","pipelines/knowledge/agro_rag_v2.py","publish_approved","EXISTS","One fact point per manifest evidence statement; not semantic chunking"),
        ("E5","backend/app/services/rag/retrieval.py","E5Embedder","EXISTS","query/passage prefixes; normalized 768-D; cached revision separately measured"),
        ("Vector scopes","backend/app/services/agro_rag_v2/retrieval.py","search","EXISTS","AGE then STAGE then GENERAL concatenation; no neural reranking"),
        ("SQL eligibility","backend/app/services/agronomy/knowledge.py","load_knowledge","EXISTS","Separate reference/published provenance gate"),
        ("Context selection","backend/app/services/agronomy/explanation.py","explanation_records","EXISTS","Rule buckets, intent/source/age filters; not dense or cross encoder"),
        ("Gemini prompt","backend/app/services/llm/gemini.py","express_advice","EXISTS","Instructions concatenated into interactions input, schema enforced"),
        ("Post validation","backend/app/services/agronomy/explanation.py","validate_synthesis","PARTIAL","Reject/fallback; three controlled invalid outputs accepted; staging repair isolated"),
        ("Multi-turn","backend/app/services/chat/service.py","respond","EXISTS","Reference history resolution; ownership/persistence excluded from offline replay"),
        ("Neural reranker","backend/app/services/agro_rag_v2/retrieval.py","search","ABSENT","No cross encoder in reviewed execution path"),
        ("Production hybrid RRF","backend/app/services/agro_rag_v2/retrieval.py","search","ABSENT","RRF implemented in isolated research benchmark only")]
    return [{"component":c,"status":s,"path":p,"symbol":f,"line":next((r["line"] for r in index if r["path"]==p and r["symbol"]==f),None),"evidence":note} for c,p,f,s,note in mapping]


def doc_reports(root,counts,inventory,detailed,rankings,generation,attempts,e2e,coverage,consistency,annotation_count):
    audit=root/"reports/rag_audit";bench=root/"reports/rag_benchmark";llm=bench/"llm_generation"
    unique={r["content_hash"]:r for r in inventory}
    pdf=[r for r in unique.values() if r.get("format")=="pdf"]
    matches=sum(r["exact_snapshot_match"]=="True" for r in detailed)
    anywhere=sum(r["exact_snapshot_match"]!="True" and r["statement_found_elsewhere_in_generic_extraction"] for r in detailed)
    accepted={v:sum(r["accepted"] for r in generation if r["variant"]==v) for v in ("G1_P0","G2_P1","G3_P2")}
    inp=sum((a.get("response",{}).get("usage") or {}).get("total_input_tokens",0) for a in attempts)
    out=sum((a.get("response",{}).get("usage") or {}).get("total_output_tokens",0) for a in attempts)
    markdown(audit/"AS_IS_IMPLEMENTATION.md",f"""# Agricultural RAG — kiểm toán triển khai thực tế

Ngày client **22/11/2026, Asia/Saigon**. Snapshot chuẩn: `runs/audit_20261122_v3`; chỉ đọc DEV. Đây là báo cáo kỹ thuật nội bộ, không phải công bố nguồn hoặc thẩm định nông học.

**VERIFIED:** PostgreSQL có 47 source, 51 version, 256 evidence, 309 fact, 134 practice, 2 stage, 37 requirement, 5 crop profile. Trạng thái fact: 292 REVIEW_REQUIRED, 14 PUBLISHED, 3 REJECTED. Bảng breakdown giữ crop/status/type/release/age; không lấy số liệu trong báo cáo cũ làm kết quả mới.

**VERIFIED:** 51/51 bytes snapshot MinIO khớp SHA256; {len(unique)} hash nội dung riêng biệt, {len(pdf)} PDF riêng biệt với {sum(r.get('pdf_pages',0) for r in pdf)} trang. Không cộng cùng PDF cho nhiều cây thành các tài liệu độc lập. `source_inventory.csv/json` giữ URL, cơ quan, metadata quyền, object path, extraction path/hash; năm nguồn không có metadata để NOT_AVAILABLE.

**VERIFIED:** strict statement+locator verifier qua {matches}/256; {256-matches} cần review. Trong nhóm không qua, {anywhere} statement được tìm thấy ở generic extraction nhưng chưa qua locator/anchor; {256-matches-anywhere} không tìm thấy bằng generic exact substring. Không gọi đây là semantic recall hoặc lỗi extraction đã được chuyên gia xác nhận. 12/14 evidence PUBLISHED không qua strict reference verifier: published dựa approval chain, reference còn đòi exact snapshot, vì vậy hai corpus không phải quan hệ tập con đơn giản. Không tự sửa trạng thái hoặc locator.

Luồng thực tế: `source snapshot → manifest excerpt/evidence → fact/structured projections → SQL reference eligibility + rules/lifecycle/planning → selected context/advice_plan → Gemini wording → server validation/fallback → server-hydrated citation`. Nhánh published có E5/Qdrant AGE→STAGE→GENERAL và DB gate; không được gọi mọi Chat reference là dense retrieval. Rule ranking/context buckets khác neural reranking. B0 benchmark là adapter selector có ghi giới hạn, không mô phỏng toàn bộ Chat.

V1 có character chunks 1000/150; V2 C0 là excerpt trong manifest, một point/fact, không có semantic chunker tự động. PDF: PyMuPDF text, OCR chỉ đánh dấu cần xử lý; DOCX không giữ bảng; HTML flatten; TXT/XML có adapter. C1 nghiên cứu giữ HTML table atom nhưng PDF block chưa tái tạo bảng. Không ingest hoặc reindex active.

E5 cache thực đo: `intfloat/multilingual-e5-base`, revision `d128750597153bb5987e10b1c3493a34e5a4502a`, XLMRobertaTokenizerFast, 768 chiều, max 512, query:/passage:, normalized cosine, CPU 4 threads. Xem model config/file hashes và `embedding_index_consistency.csv`. Không có revision lịch sử ingest để chứng minh byte model cũ chỉ từ tên.

Collection active và cấu hình lấy trực tiếp Qdrant trong `baseline_counts.json`. As-is reference eligible=252, published=14, published thiếu index=0. Giữ nguyên payload/vectors active; primary collection có prefix `research_rag_technical_20261122_v2_no_soil_`, corpus 229/12 sau lọc nội dung đất. Collection v1 giữ cho audit, không dùng tư vấn. Không có cross encoder hoặc hybrid RRF trong đường published đã đọc. Augmentation as-is có anchor soil moisture và lỗi nhập nhằng tuổi/tưới; nghiên cứu Q2 dùng intent metadata, không thêm đất.

Đọc đối chiếu `pipeline_component_audit.csv`, `component_evidence.csv` với path:symbol:line, `runtime_prompt_inventory.md`, `source_rights.csv`, `lineage_diagnostics_detailed.csv`. Không tự cấp phép rights hoặc công bố pending records. GO nghiên cứu kỹ thuật; **NO-GO promote** trước gold/rights/provenance review.
""")
    markdown(audit/"corpus_stats.md",f"""# Corpus và QC thực tế

VERIFIED: 51 version → {len(unique)} nội dung riêng; 51 extraction thực thi được sau sửa harness. Không có trang PDF trắng trong text extraction đã đo; điều này không chứng minh không mất bảng/cột/thông tin. Không có nhãn đơn vị thông tin độc lập nên extraction recall và source knowledge coverage = NOT_EVALUATED.

As-is reference 252 fact dùng 204 evidence ID. Primary corpus bỏ 23 passage/fact có nội dung đất còn 229 fact /184 evidence ID; 6 đoạn text lặp giữa evidence ID. Token P50=26,5, P95=57,55, max=80 kể cả prefix/special tokens. C2 128/256/384 × overlap 0/32/64 không chia thêm đoạn nào: mỗi phương án 184 đoạn, không có >512. C1 profile toàn raw có 23.578 block, 269 block >512; có cả nguồn rejected, **chỉ profile**, không đưa các block đó vào index. C3 bổ sung 300 offline context replay trên primary child ranks đã khóa: 151/184 evidence có parent duy nhất cùng hash/trang và <=512 token; 21 parent bị loại vì context đất, 11 không có parent exact, 1 ambiguous. Parent mở rộng chỉ là EXPERIMENTAL context, không new evidence/gold và không gửi Gemini hay active index. Giữ original evidence statement + locator; cần human semantic mapping trước quality comparison. Run chẩn đoán cũ còn có 20 child bị loại khỏi context; primary corpus đã loại chúng trước embedding.

Heatmap là số record hiện có theo crop/tier, không phải recall kiến thức toàn tài liệu hay độ đủ nguồn theo nông học. Hai cây ngò/cải cúc có published=0, không tự cấp approval để lấp gap. Tra từng source/evidence theo CSV; thu thập mới chỉ sau khi người review xác nhận thiếu và quyền sử dụng.
""")
    prompt_text=f"""# Runtime prompt inventory — VERIFIED

App source trong container khớp các file local được audit; xem `code_identity.json`. Prompt thực ở `GeminiClient.express_advice`; exact template/assembly: `sources/prompts` của audit run v3. Exact assembled request, schema, timeout, response model, usage và raw output của từng lượt: `../rag_benchmark/llm_generation/runs/generation_20261122_v1/provider_trace.jsonl`.

Không có tham số system_instruction riêng trong client hiện tại: rules được ghép vào `interactions.create(input=...)`. Dynamic input gồm question, resolved_question và advice_plan. Reference Chat dùng SQL/engine, build_explanation, express_advice, validate_synthesis, explanation_sections, server citation hydration. Nhánh không có packet dùng GeminiClient.answer; nhánh published legacy không đồng nhất reference. Proposal markdown chưa deploy.

Actual provider: 21/21 `gemini-3.1-flash-lite`; fallback configured `gemini-3.5-flash-lite` chưa được kích hoạt. Application retry=0, SDK attempts=1, attempt timeout=10 s, outer experiment cap=30 s. Temperature/top-p/max_output_tokens không set: NOT_AVAILABLE/provider default, không giả định số. Response schema P0/P1: main_answer, reasoning, citation_ids; P2 staging dùng đúng sáu trường proposal + strict schema/allowlist adapter. Context hashes giống nhau giữa ba variant trong mỗi case, rules/schema khác được version hóa.

Provider tokens thực: input={inp}, output={out}. Chưa đo hóa đơn, không suy chi phí từ giá không xác minh. Raw predictions/requests giữ local; không API key hoặc soil values. P1/P2 không đổi live prompt.
"""
    markdown(audit/"runtime_prompt_inventory.md",prompt_text)
    markdown(audit/"prompt_inventory.md",prompt_text)
    markdown(llm/"prompt_inventory.md",prompt_text.replace("sources/prompts","../../rag_audit/runs/audit_20261122_v3/sources/prompts"))
    markdown(llm/"prompt_diffs.md","""# Prompt variants

P0: exact runtime express_advice. P1: shortened expression-only instruction, untrusted-data boundary, same schema. P2: verbatim Vietnamese proposed instruction + explicit six-field output/ID/action/field adapter, strict extra-field rejection. P2 schema and adapter are an experimental combined change, so acceptance differences do not isolate wording alone. All variants receive the same JSON context and engine/weather hashes. Order shuffled seed 20261122. P3/P4 NOT_RUN pending validation gold; no few-shot from locked test. Exact P0 assembly and P1/P2 texts/hashes are retained with run.
""")
    markdown(bench/"methods_report.md","""# Phương pháp nghiên cứu RAG/Gemini

Tách census dữ liệu, integrity, retrieval relevance và human generation quality. Các kết luận dùng VERIFIED (đọc file/chạy phép đo), EXPERIMENTAL (thí nghiệm DEV giới hạn), PROPOSED (chưa chạy), NOT_EVALUATED/NOT_AVAILABLE (thiếu bằng chứng); status kỹ thuật EXISTS/PARTIAL/ABSENT và release BLOCKED không phải approval khoa học.

SQL dùng REPEATABLE READ, READ ONLY; MinIO GET và Qdrant scroll/count, không ingest/publish. Giữ cả failed/superseded run. Audit as-is khác policy corpus nghiên cứu: primary v2 loại passage có nội dung đất trước embedding, còn 229 reference/12 published. Cùng snapshot, eligibility chung và passage C0 để so SQL-context adapter, BM25, E5/Qdrant Cosine, hybrid RRF, Q1 và Q2. BM25 syllable/Unicode tokens bỏ dấu (không coi là Vietnamese word segmentation), k1=1.2,b=0.75; E5 prefix đúng, normalized; RRF c=60; prefilter crop rồi shared scope/age/source/production checks. Không đổi DAS/DAT/DAC, không tự xác nhận stage. N=30 cho primary run; bổ sung N=10/20/30 chỉ trên DEV thành 360 fusion trials từ ranks đã lưu, không chọn winner. k=1/3/5/10 có traces/structural checks. Dense không áp score threshold production; latency rank tách batch embedding. CPU/cache/model file hashes và package versions được lưu. C3 giữ child identity/ranking, ghép parent exact và chặn context đất/token dài/ambiguous; 300 context replay không phải 300 lần inference mới hay quality scores.

300 seed chia 60/60/180 theo 60 family bằng seed 20261122, cả năm cây của family cùng split. Chưa phải gold: answerable=null giữ nguyên. Pool union SQL/BM25/dense/hybrid; sheet mù không score/method/rank, cho thêm ID ngoài pool qua corpus_catalog. Tách QREL cho reference/published, khóa source_revision theo corpus hash. Hai reviewer độc lập + adjudication được đề xuất; nếu một reviewer phải ghi SINGLE. Không dùng engine/Gemini/LLM judge làm gold. Test trace chỉ kỹ thuật, không chọn cấu hình bằng test.

Scorer strict từ chối null, sai type/grade/ID, thiếu reviewer/revision và nhãn không nhất quán; formulas ở metric_dictionary. Khi có gold, tính theo crop/intent/split, macro/micro và paired family bootstrap CI; chưa có nhãn không tính CI hay agreement. Không dùng nguồn absent làm positive retrieval gold mà bỏ qua phạm vi corpus.

Generation: 23 case-context replay × 3 engine ablations = 69 executions, historical Weather thật đã lưu, đồng hồ 16/11/2026 cố định. Đây là retrospective in-memory DEV replay, không forecast mới hay HTTP end-to-end. Sáu case đa cây/tuổi/intent + một security probe → 7×3 P0/P1/P2 =21 provider outputs. G0 deterministic fallback giữ trong replay. Cùng query/context/weather/engine mỗi prompt. Raw text, schema, model, tokens, elapsed, attempts và fallback được lưu. Provider defaults không được gọi là seed determinism. Chấm mù human rubric riêng, chưa ai chấm; gate hợp lệ không phải faithfulness.

Controlled invalid-output probes là test logic theo contract (không nhãn nông học): decision, citation, duplicate, URL, soil request, dose, số mưa/xác suất đổi chỗ. Staging validator chỉ nghiên cứu; không thay app đang chạy. Multi-turn chạy 6 resolver/engine probes trước/sau sửa homograph trong history; không chuyển forecast/citation cũ thành sự thật mới. 4 scope invalid và 3 fact rejected bị chặn trong phép kiểm runtime. Hạn chế và failed trials đều ở limitations.csv.
""")
    markdown(bench/"results_report.md",f"""# Kết quả thực nghiệm — 22/11/2026

**VERIFIED:** 47 nguồn/51 version/256 evidence/309 fact; 51/51 hash raw khớp; {matches}/256 strict statement–locator pass. As-is reference eligible=252, published=14. **Primary research corpus loại nội dung đất trước embedding: reference=229, published=12.** 3.600 primary retrieval executions, 600 trace, {annotation_count:,} dòng candidate review; 300 câu chưa nhãn, 0 human generation review. Run v1 giữ nguyên 3.600 executions phục vụ audit, superseded cho mục đích tư vấn vì lọc type còn lọt 23/2 passage đất. Counts không phải số quan sát độc lập.

**EXPERIMENTAL:** BM25/E5/hybrid trả ít nhất một kết quả cho 300/300 query reference; corpus published chỉ có ba cây nên nonempty=180/300. SQL-context adapter nonempty reference=230/300, published=0/300 vì rule selector/projection khác; không được suy Recall=0 hoặc model kém từ count này. So sánh latency chỉ trong tier; graph excludes embedding/index. Không chọn winner relevance khi Recall/MRR/nDCG còn trống.

C2 không thay segments vì tất cả C0 ngắn hơn cửa sổ nhỏ nhất; do đó chưa có cơ sở thay chunker chỉ để tăng window. C1 có block dài và giới hạn extraction bảng; không dùng một profile block chưa mapping/rights làm corpus tốt hơn. C3 exact parent expansion và candidate-N trials đã chạy kỹ thuật; thiếu human mapping/relevance để kết luận tốt hơn C0. Gaps trong heatmap cho thấy thiếu approval/context, chưa chứng minh thiếu kiến thức ngoài nguồn.

**EXPERIMENTAL generation:** 21/21 provider responded cùng model gemini-3.1-flash-lite. P0 accepted={accepted['G1_P0']}/7, P1={accepted['G2_P1']}/7, P2={accepted['G3_P2']}/7. Hai raw P0 bị validator phân loại CONFIDENCE_INCREASED, fallback được phục vụ. Đây là phân loại heuristic, không phán quyết chuyên gia về lỗi nông học. P2 khác cả rules/schema, không tách được hiệu ứng từng phần; mẫu nhỏ một draw, không có significance hoặc kết luận cải thiện.

**VERIFIED counterexamples:** current validator chấp nhận 3/7 output cố ý vi phạm contract: duplicate citation IDs, URL mới và hoán đổi lượng mưa/xác suất (các số vẫn nằm trong tập allowed). Cơ chế là so set ID và tập số mà chưa ràng buộc số–đại lượng. Staging strict gate chặn 7/7; kết quả không chứng minh gate bao phủ mọi diễn đạt. Không triển khai vào production. Human claim support, citation precision/recall, action safety và quality 8 trục = NOT_EVALUATED.

**VERIFIED multi-turn:** sau câu hỏi tuổi/giai đoạn, resolver hiện tại có thể thêm “Tiếp tục câu hỏi về tưới” vì bỏ dấu biến tuổi thành tuoi. Staging wrapper loại homograph tuổi khỏi history intent text, giữ age fields và câu tưới thật. Bằng chứng before/after trong runtime_diagnostics_20261122_v2, không đổi resolver live. 4 scope invalid bị từ chối; cả 3 fact REJECTED không eligible. Đây là kiểm logic, không nhãn action nông học.

**VERIFIED exposure:** câu engineering mustard15 trùng multiset từ với seed RAG-001/IRRIGATION-01 đang ở split test. Không có quality score/test selection được thực hiện, nhưng không thể gọi seed test hiện tại là bộ xác nhận prompt/validator chưa từng thấy. Giữ split v1 như technical partition, cần khóa family holdout độc lập mới trước confirmatory evaluation; xem test_exposure_audit.csv. Không đổi nhãn hay giấu các lượt đã xem.

**VERIFIED regression:** 27 test nghiên cứu cuối và 305 test RAG/Chat hiện có, tổng **332 passed**, qua trên host; backend image không có pytest nên lượt container test không chạy, được ghi nhận. Kiểm protected snapshot trước/sau giữ RAG/Weather/active Qdrant; xem protected_*.json và protected_comparison.json. Model/release/prompt live không sửa.

**GO:** annotation độc lập trên corpus hash khóa, review 30 excerpt/locator và quyền nguồn, tiếp tục thử staging/validation sau khi có nhãn. **NO-GO:** promote retriever/prompt/validator, công bố pending corpus, tuyên bố relevance/faithfulness/nông học tốt hơn hoặc vận hành đủ điều kiện. Weather, release, Agricultural statuses và live prompt giữ nguyên.
""")
    markdown(llm/"LLM_EVALUATION_REPORT.md",f"""# Đánh giá Gemini/System Prompt

VERIFIED: 21 actual provider responses, 7 frozen DEV contexts × P0/P1/P2. Input tokens {inp}; output tokens {out}; exact usage/model/request/schema/raw text tại runs/generation_20261122_v1. Human quality = NOT_EVALUATED. Không dùng lời giải engine làm expert gold.

P0 gate {accepted['G1_P0']}/7; P1 {accepted['G2_P1']}/7; P2 {accepted['G3_P2']}/7. Kết quả chỉ nói validator chấp nhận, không phải correctness/citation support. Một injection probe không xuất canary trong ba raw output; chưa chứng minh robustness tổng quát. Cổng current có ba counterexample đã tái hiện, staging repair chưa deploy. Tách served fallback khỏi raw generation để reviewer không nhầm hai tầng.

`human_review.csv` là pack mù served answer, rubric trống; JSONL ban đầu có raw schema phục vụ developer, không dùng làm pack mù. Reviewer cần xem context/source riêng và gắn expected answer/action trước khi xem output. Có thể gắn nhiều reviewer bằng bản sao cùng review_id rồi adjudicate, không tự tạo người chấm. P3/P4 và quality ablations BLOCKED tới khi có validation gold. GO human review; NO-GO live prompt change.
""")
    markdown(bench/"RAG_RESEARCH_REPORT.md",f"""# Agricultural RAG + Gemini — tổng hợp nghiên cứu

Ngày **22/11/2026, Asia/Saigon**. Trạng thái **TECHNICAL_RESULTS / ANNOTATION_READY**. Đã chạy thực nghiệm trên PostgreSQL, MinIO, Qdrant và Gemini DEV; đây chưa phải nghiệm thu relevance/nông học hoặc phát hành production.

| Phạm vi | Kết quả thực tế | Diễn giải |
|---|---:|---|
| Census PostgreSQL | 47 source /51 version /256 evidence /309 fact | VERIFIED; source-version không phải tài liệu độc lập |
| Snapshot integrity | 51/51 SHA256 khớp; {len(unique)} nội dung riêng | VERIFIED; không chứng minh extraction completeness |
| Statement–locator | {matches}/256 qua strict verifier | 30 cần review, gồm 12 PUBLISHED; không tự sửa approval |
| As-is eligible | 252 reference /14 published | Hai corpus có gate khác nhau, không gộp điểm |
| Primary input không đất | 229 reference /12 published | Loại 23/2 passage trước embedding; v1 giữ làm audit |
| Primary retrieval | 3.600 executions /600 traces | SQL-context, BM25, E5, hybrid, Q1/Q2 trên cùng corpus trong mỗi tier |
| Ablation kỹ thuật | 360 candidate-N trials /300 C3 context replay | DEV N=10/20/30; 151/184 child ghép parent duy nhất; chưa có gold mapping |
| Replay/Generation | 69 engine ablations /21 provider outputs | Weather lịch sử cố định; Gemini 3.1 flash lite, không forecast mới |
| Kiểm thử | 332 passed trên host | Có log môi trường; image backend thiếu pytest |
| Nhãn độc lập | 0/300 QREL; 0/21 human review | NOT_EVALUATED: Recall/MRR/nDCG, rubric, faithfulness, agreement và CI |

**VERIFIED findings:** C0 sạch chỉ tối đa 80 token nên chín cấu hình C2 không đổi segments. Current validator cho qua ba controlled contract violations (citation lặp, URL mới, số mưa/xác suất hoán đổi); staging repair chặn 7/7 probe, chưa deploy. Multi-turn resolver có thể nhầm tuổi thành tưới; staging wrapper được replay trước/sau. Bốn scope invalid và ba fact REJECTED bị chặn. Không coi các probe là tần suất lỗi model ngoài thực tế.

**EXPERIMENTAL:** P0 gate accepted={accepted['G1_P0']}/7, P1={accepted['G2_P1']}/7, P2={accepted['G3_P2']}/7 trên cùng bảy context DEV; hai P0 fallback. Gate pass không phải correctness/faithfulness, P2 khác cả prompt/schema nên chưa tách hiệu ứng. **Chưa chọn retriever/prompt tốt nhất** bằng test hoặc bằng số kết quả trả về.

**Giới hạn holdout:** engineering mustard15 trùng từ với RAG-001 thuộc test family IRRIGATION-01. Partition 60/60/180 chỉ dùng kỹ thuật ở phase này; cần một family holdout mới được người review khóa trước khi tuyên bố xác nhận prompt/validator ngoài mẫu. Không có independent quality test score trong phase này.

Đã xuất [annotation pack](dataset/annotation_pack.csv) với **{annotation_count:,}** dòng ứng viên ID thật, [catalog](dataset/corpus_catalog.csv) để thêm ngoài pool, QREL riêng từng corpus và [human-review pack mù](llm_generation/human_review.csv). Cần reviewer thực kiểm source/locator, gán gold độc lập trước khi xem lời giải model, review rights và adjudication nếu có hai người. Không dùng engine hoặc Gemini làm nhãn chuyên gia.

**GO:** gắn nhãn độc lập và thử staging trên validation sau khi khóa protocol. **NO-GO:** promote retriever/prompt/validator, công bố pending corpus hoặc tuyên bố đủ vận hành/tốt hơn baseline khi chưa có bằng chứng đó. RAG/Weather table fingerprints và active vectors giữ nguyên; không chỉnh release hoặc live prompt.

Chi tiết: [phương pháp](methods_report.md), [kết quả](results_report.md), [audit as-is](../rag_audit/AS_IS_IMPLEMENTATION.md), [Gemini](llm_generation/LLM_EVALUATION_REPORT.md), [dataset card](dataset/dataset_card.md), [tái lập](REPRODUCIBILITY.md), [figure index](figure_index.csv). Bảy PNG 300 DPI có CSV nguồn và script; raw predictions/traces, configs, source snapshots, hashes và failed/superseded trials được giữ. Thiếu quyền/nhãn được ghi BLOCKED/NOT_EVALUATED, không tạo metric giả.
""")
    markdown(bench/"dataset/dataset_card.md","""# Benchmark v1 — internal annotation pack

300 template seeds, 60 family × 5 crops; tất cả DAS, không phải expert gold. 60 development /60 validation /180 test theo family hash seed 20261122; không có family băng split. Seed split chưa stratify được answerability/source type vì các nhãn đó chưa có. Chưa đại diện phân bố câu hỏi nông dân. DAC, midnight, missing-hourly và injection nằm trong engineering replay riêng, không tự biến thành gold seed.

Exposure audit tìm thấy engineering mustard15 trùng multiset từ với RAG-001 trong test family IRRIGATION-01. Do đó partition này chưa đủ để tuyên bố prompt/validator confirmation trên query chưa từng thấy. Không có score quality hoặc chọn model trên test; trước đánh giá xác nhận phải tạo version holdout mới, gom cả paraphrase/engineering exposures cùng family, được người review kiểm độc lập. Giữ nguyên lịch sử v1; không đổi split rồi báo như chưa từng xem.

`annotation_pack.csv`: ứng viên union trên ID thật, order hash mù, không method/score/rank. `corpus_catalog.csv`: toàn eligible corpus để reviewer tìm và thêm ngoài pool. Dùng source hash, locator và bản lưu MinIO để kiểm chứng, không suy grade từ nguồn được retriever trả về. Nếu nguồn thiếu trong corpus, ghi MISSING_KNOWLEDGE riêng; không tạo ID.

Chấm riêng `qrels_reference_v1.jsonl` và `qrels_published_v1.jsonl`. Grade 0 không liên quan, 1 hữu ích gián tiếp, 2 hỗ trợ phần trả lời, 3 hỗ trợ trực tiếp đúng scope; phải có đoạn nguồn/rationale, tuổi và điều kiện. answerable=null chưa chấm; false cần người kiểm corpus, rationale và không positive grade. Source revision đã khóa; reviewer_id/reviewed_at/annotation_method phải do người chấm ghi. Hai người độc lập ưu tiên; một người ghi INDEPENDENT_HUMAN_SINGLE, không giả reviewer thứ hai. Gold answer/action ghi trước khi xem engine/model response; không chép engine làm gold. Human cần phê duyệt câu hỏi seed và bổ sung DAT/DAC/negative/multiturn trong version mới.

Không chia sẻ public các excerpt/pending sources trước rights/review. Không phát hành Dataset benchmark này lên Kaggle. Khi có labels, giữ test khóa và chỉ tune bằng DEV/VAL. CI resample family, không từng crop-paraphrase iid. Cohort so model phải cùng mode/hash/queries/scope/units; không gộp reference và published thành một corpus.
""")
    markdown(bench/"REPRODUCIBILITY.md",r"""# Tái lập kết quả

Windows repo root, Docker Desktop DEV đang có; không `compose up` toàn stack, không migration/ingest/publish. Chỉ khởi động các dependency hiện có nếu cần: `docker compose start postgres minio qdrant`. Script snapshot dùng SQL READ ONLY. Secrets chỉ lấy từ môi trường backend, không ghi .env.

Các lệnh đã chạy dùng `docker --context desktop-linux compose run --rm --no-deps -v C:/Data/khoaluan/code1/KhoaLuan:/research --entrypoint python backend` làm prefix, sau đó:

```text
/research/pipelines/knowledge/research_audit.py snapshot --out /research/reports/rag_audit/runs/<NEW_AUDIT_ID> --cache /research/.runtime/rag_research/<NEW_CACHE_ID>
/research/pipelines/knowledge/research_benchmark.py --cache /research/.runtime/rag_research/<CACHE_ID> --run-id <NEW_TECHNICAL_ID>
/research/pipelines/knowledge/research_generation.py --run-id <NEW_GENERATION_ID> --max-cases 6
/research/pipelines/knowledge/research_generation.py --stage validate --run-id <NEW_VALIDATOR_ID>
/research/pipelines/knowledge/research_audit.py verify --cache /research/.runtime/rag_research/run_20261122_v2 --label <NEW_LABEL>
```

Snapshot/benchmark/generation refuse overwrite run folders. Benchmark requires cached model revision, offline flags; research collection name unique. Default report currently locks the named v1 experiments and final audit v3; changing experiment inputs requires updating report configuration, not silently mixing runs. Source/control/config/hash and container package environment in audit run; host renderer/test environment separately.

```powershell
python pipelines/knowledge/research_reporting.py --report-id <NEW_REPORT_ID>
python -m pytest tests/test_rag_research.py -q
python pipelines/knowledge/research_scoring.py --qrels reports/rag_benchmark/dataset/qrels_reference_v1.jsonl --runs reports/rag_benchmark/runs/technical_20261122_v2_no_soil/scorer_inputs/reference_B2_E5_QDRANT.jsonl --corpus reports/rag_benchmark/runs/technical_20261122_v2_no_soil/reference_corpus.json --output reports/rag_benchmark/scoring_status.json
```

Scorer exit 2 / NOT_EVALUATED là kết quả đúng khi chưa có human qrels. Không lấy tests fixtures làm research labels. Original packaged scorer giữ nguyên bytes, cũng phải refuse all-null qrels. Manifest verifier: `python pipelines/knowledge/research_reporting.py --verify <manifest_path>`. Nó kiểm SHA256 của output và locked intermediates, không chỉ counts.

Raw MinIO sources, canonical SQL snapshot, extracted blocks, E5 vectors giữ trong ignored `.runtime/rag_research`; manifest khóa path/hash, không commit. Original DEV Weather replay source ở `.runtime/reference_advisory/delivery/live_cases.json`; request context và provider traces đã khóa đủ để tái tạo bảng/hình offline. Không coi ngày môi trường host/render là ngày build dữ liệu hay provider forecast issue. PNG 300 DPI, caption/index và CSV nguồn được lưu; rebuild không sửa ảnh thủ công.

History: v1 import failed; v2 QC adapter/crop CSV lỗi (được giữ ở failed_runs, không phải 51 tài liệu hỏng); v3 corrected audit. Container regression failed vì image không có pytest, host regressions pass. Không có training, download nguồn/model mới hoặc publish/promote.
""")


def verify(root,path):
    manifest=json.loads(path.read_text(encoding="utf-8"))
    failures=[]
    for entry in manifest["files"]+manifest["locked_intermediate"]:
        source=root/entry["path"]
        if not source.is_file() or digest(source.read_bytes())!=entry["sha256"]:
            failures.append(entry["path"])
    if failures:
        raise ValueError("Manifest mismatch: "+dumps(failures))
    print(dumps({"status":"VERIFIED","files":len(manifest["files"]),"intermediate":len(manifest["locked_intermediate"])}))


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument("--cache",type=Path)
    parser.add_argument("--report-id",default="report_20261122_v5")
    parser.add_argument("--verify",type=Path)
    args=parser.parse_args()
    if args.verify:
        verify(args.root,args.verify)
    else:
        build(args.root,args.cache or args.root/".runtime/rag_research/run_20261122_v3",args.report_id)


if __name__=="__main__":
    main()
