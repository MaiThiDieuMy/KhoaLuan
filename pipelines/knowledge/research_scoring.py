"""Strict independent-human QREL scoring, grouped by question family.

No empty/null labels are converted to negative relevance. Technical fixture
scores from tests are never exported as research results.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import random
import statistics


class UnannotatedError(ValueError):
    pass


def validate_qrels(rows, corpus_ids):
    if len({r["qid"] for r in rows}) != len(rows):
        raise ValueError("Duplicate qid")
    annotated=[r for r in rows if r.get("answerable") is not None]
    if not annotated:
        raise UnannotatedError("NOT_EVALUATED: independent human annotations required")
    for row in annotated:
        if type(row["answerable"]) is not bool:
            raise ValueError("answerable must be boolean or null")
        if not row.get("reviewer_id") or not row.get("reviewed_at") or not row.get("source_revision"):
            raise ValueError("Human reviewer, timestamp and frozen source revision required")
        if row.get("annotation_method") not in {"INDEPENDENT_HUMAN_SINGLE", "INDEPENDENT_HUMAN_ADJUDICATED"}:
            raise ValueError("Independent human annotation method required; no engine/LLM gold")
        grades=row.get("grades")
        if not isinstance(grades,dict) or any(type(g) is not int or not 0<=g<=3 for g in grades.values()):
            raise ValueError("Grades must be integer 0..3")
        if set(grades)-set(corpus_ids):
            raise ValueError("QREL ID outside frozen eligible corpus")
        positives=any(g>0 for g in grades.values())
        if row["answerable"] != positives:
            raise ValueError("Answerable needs positive gold; unanswerable must not contain positive gold")
        if not row["answerable"] and not row.get("rationale"):
            raise ValueError("Unanswerability requires independent corpus-search rationale")
    return annotated


def eval_case(gold,pred,k):
    if k<1:
        raise ValueError("k must be positive")
    ranked=pred["ranked_fact_ids"]
    if len(ranked)!=len(set(ranked)):
        raise ValueError("Duplicate fact IDs anywhere in ranking")
    truth={fid:g for fid,g in gold["grades"].items() if g>0}
    if not gold["answerable"]:
        return {"empty_return":int(not ranked),"hit":None,"recall":None,"precision":None,"mrr":None,"ndcg":None}
    ranked=ranked[:k]
    hits=sum(fid in truth for fid in ranked)
    dcg=lambda grades:sum((2**g-1)/math.log2(i+2) for i,g in enumerate(grades))
    return {"hit":int(hits>0),"recall":hits/len(truth),"precision":hits/k,
        "mrr":next((1/(i+1) for i,fid in enumerate(ranked) if fid in truth),0),
        "ndcg":dcg([truth.get(fid,0) for fid in ranked])/dcg(sorted(truth.values(),reverse=True)[:k])}


def paired_family_ci(differences,families,seed=20261122,repeats=2000):
    """Resample families together; paired differences already share cases."""
    groups={f:[d for d,g in zip(differences,families) if g==f] for f in set(families)}
    if len(groups)<2:
        return {"status":"NOT_AVAILABLE","reason":"At least two independent families required"}
    rng=random.Random(seed)
    keys=sorted(groups)
    means=[]
    for _ in range(repeats):
        sampled=[d for f in rng.choices(keys,k=len(keys)) for d in groups[f]]
        means.append(statistics.mean(sampled))
    means.sort()
    return {"difference":statistics.mean(differences),"ci_low":means[int(.025*(repeats-1))],"ci_high":means[int(.975*(repeats-1))],"families":len(groups),"seed":seed,"repeats":repeats}


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument("--qrels",required=True,type=Path)
    parser.add_argument("--runs",required=True,type=Path)
    parser.add_argument("--corpus",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--k",nargs="+",type=int,default=[1,3,5,10])
    args=parser.parse_args()
    read=lambda p:[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    qrels=read(args.qrels)
    corpus=json.loads(args.corpus.read_text(encoding="utf-8"))
    try:
        annotated=validate_qrels(qrels,corpus["fact_ids"])
    except UnannotatedError as error:
        args.output.write_text(json.dumps({"status":"NOT_EVALUATED","reason":str(error),"annotated":0},indent=2)+"\n",encoding="utf-8")
        raise SystemExit(2)
    rows=read(args.runs)
    runs={r["qid"]:r for r in rows}
    if len(runs)!=len(rows) or any(q["qid"] not in runs for q in annotated):
        raise ValueError("Need exactly one run row per annotated query")
    if any(r.get("corpus_sha256")!=corpus["corpus_sha256"] for r in rows):
        raise ValueError("Run corpus hash mismatch")
    result={"status":"EVALUATED_INDEPENDENT_HUMAN_QRELS","annotated":len(annotated),"per_query":[]}
    for q in annotated:
        if q["source_revision"]!=corpus["corpus_sha256"]:
            raise ValueError("QREL corpus revision mismatch")
        for k in args.k:
            result["per_query"].append({"qid":q["qid"],"k":k,**eval_case(q,runs[q["qid"]],k)})
    # Per-query outputs retain all denominators for later group/macro analysis.
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
