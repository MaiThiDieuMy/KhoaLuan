"""Local, blind human annotation workflow. Never calls an engine or an LLM.

Run ``python pipelines/knowledge/research_annotation.py --help``. Reviewer
sessions live in ignored .runtime, not in the immutable experiment inputs.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import webbrowser

from research_audit import digest, jsonl, table, write
from research_scoring import validate_qrels

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "reports/rag_benchmark/dataset"
TECHNICAL = ROOT / "reports/rag_benchmark/runs/technical_20261122_v2_no_soil"
CACHE = ROOT / ".runtime/rag_research/run_20261122_v3"


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def csv_rows(path):
    import csv
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def human_id(value):
    value = value.strip()
    if not value or any(token in value.casefold() for token in ("codex", "gemini", "engine", "fixture", "llm", "assistant")):
        raise ValueError("Use the actual human reviewer ID; agent/model identities are forbidden")
    return value


class ReviewSession:
    def __init__(self, path, dataset=DATASET, technical=TECHNICAL, cache=CACHE):
        self.path, self.dataset, self.technical, self.cache = map(Path, (path, dataset, technical, cache))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS reviews (reviewer TEXT, mode TEXT, qid TEXT, document TEXT NOT NULL, PRIMARY KEY(reviewer,mode,qid))")
        self.db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, time TEXT, reviewer TEXT, mode TEXT, qid TEXT, document TEXT)")
        self.queries = {q["qid"]: q for q in read_rows(self.dataset / "queries_v1.jsonl")}
        self.corpora = {mode: json.loads((self.technical / f"{mode}_corpus.json").read_text(encoding="utf-8")) for mode in ("reference", "published")}
        self.catalog = {(r["mode"], r["fact_id"]): r for r in csv_rows(self.dataset / "corpus_catalog.csv")
                        if r["fact_id"] in self.corpora[r["mode"]]["fact_ids"]}
        self.pool = {}
        for row in csv_rows(self.dataset / "annotation_pack.csv"):
            if (row["mode"], row["fact_id"]) in self.catalog:
                self.pool.setdefault((row["mode"], row["qid"]), []).append(row["fact_id"])
        identity = digest({"files": {str(p): digest(p.read_bytes()) for p in
                           [self.dataset / name for name in ("queries_v1.jsonl", "annotation_pack.csv", "corpus_catalog.csv")]
                           + [self.technical / f"{mode}_corpus.json" for mode in self.corpora]}})
        old = self.db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
        if old and old[0] != identity:
            raise ValueError("Frozen annotation input changed; create a new session database")
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('identity',?)", (identity,))
        self.db.commit()

    def get(self, reviewer, mode, qid):
        human_id(reviewer)
        if mode not in self.corpora or qid not in self.queries:
            raise ValueError("Unknown corpus or qid")
        row = self.db.execute("SELECT document FROM reviews WHERE reviewer=? AND mode=? AND qid=?", (reviewer, mode, qid)).fetchone()
        return json.loads(row[0]) if row else {"qid": qid, "mode": mode, "reviewer_id": reviewer,
              **{k: self.queries[qid].get(k) for k in ("question", "crop_id", "intent", "family_id", "split")},
              "grades": {}, "candidate_rationales": {}, "answerable": None, "rationale": "", "complete": False,
              "source_revision": self.corpora[mode]["corpus_sha256"], "annotation_method": "INDEPENDENT_HUMAN_SINGLE"}

    def save(self, doc):
        doc["reviewed_at"] = datetime.now(timezone.utc).isoformat()
        values = (doc["reviewer_id"], doc["mode"], doc["qid"], json.dumps(doc, ensure_ascii=False))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)", values)
            self.db.execute("INSERT INTO events(time,reviewer,mode,qid,document) VALUES (?,?,?,?,?)", (doc["reviewed_at"], *values))

    def check_access(self, qid, phase):
        split = self.queries[qid]["split"]
        if split != phase:
            raise ValueError(f"Query belongs to {split}, not {phase}")
        if phase == "test":
            receipt = self.db.execute("SELECT value FROM meta WHERE key='test_unlock'").fetchone()
            if not receipt:
                raise ValueError("TEST_LOCKED: independent holdout review and final-configuration freeze receipt required")

    def grade(self, reviewer, mode, qid, fid, grade, rationale, phase="development"):
        self.check_access(qid, phase)
        if (mode, fid) not in self.catalog or type(grade) is not int or grade not in range(4) or not rationale.strip():
            raise ValueError("Need eligible fact ID, integer grade 0..3 and source-based rationale")
        doc = self.get(reviewer, mode, qid)
        doc.update(complete=False)
        doc["grades"][fid] = grade
        doc["candidate_rationales"][fid] = {"rationale": rationale, "reviewed_at": datetime.now(timezone.utc).isoformat()}
        self.save(doc)

    def question(self, reviewer, mode, qid, answerable, rationale, phase="development"):
        self.check_access(qid, phase)
        if type(answerable) is not bool or not rationale.strip():
            raise ValueError("Need boolean answerability and independent corpus-search rationale")
        doc = self.get(reviewer, mode, qid)
        doc.update(answerable=answerable, rationale=rationale, complete=False)
        self.save(doc)

    def finish(self, reviewer, mode, qid, phase="development"):
        self.check_access(qid, phase)
        doc = self.get(reviewer, mode, qid)
        missing = set(self.pool.get((mode, qid), [])) - doc["grades"].keys()
        if missing:
            raise ValueError(f"{len(missing)} pooled candidates still ungraded; partial draft retained")
        validate_qrels([doc], self.corpora[mode]["fact_ids"])
        doc["complete"] = True
        self.save(doc)

    def blind_candidate(self, mode, fid):
        row = self.catalog[(mode, fid)]
        # Explicit allowlist: no score/rank/method, lifecycle or verifier hint.
        return {k: row[k] for k in ("fact_id", "evidence_id", "crop_id", "statement", "source_title", "source_url", "locator", "source_hash", "source_version_id")}

    def snapshot(self, mode, fid):
        row = self.catalog[(mode, fid)]
        paths = list((self.cache / "raw").glob(row["source_hash"] + ".*"))
        if len(paths) != 1 or digest(paths[0].read_bytes()) != row["source_hash"]:
            raise ValueError("Snapshot missing or SHA256 mismatch")
        return paths[0].resolve()

    def export(self, reviewer, output):
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
        coverage = {}
        for mode in self.corpora:
            docs = [json.loads(r[0]) for r in self.db.execute("SELECT document FROM reviews WHERE reviewer=? AND mode=?", (reviewer, mode))]
            complete = [d for d in docs if d["complete"]]
            if complete:
                validate_qrels(complete, self.corpora[mode]["fact_ids"])
            jsonl(output / f"qrels_{mode}.jsonl", complete)
            coverage[mode] = {"questions_completed": len(complete), "questions_total": len(self.queries),
                              "candidates_graded_complete": sum(len(d["grades"]) for d in complete),
                              "draft_questions": sum(not d["complete"] for d in docs),
                              "unjudged_outside_pool": "UNKNOWN; pool completeness is not full-corpus relevance coverage"}
        write(output / "coverage.json", {"reviewer_id": human_id(reviewer), "coverage": coverage,
                    "status": "HUMAN_ANNOTATIONS" if any(v["questions_completed"] for v in coverage.values()) else "NOT_EVALUATED"})
        return coverage

    def agreement(self, first, second, output):
        if human_id(first) == human_id(second):
            raise ValueError("Two distinct independent reviewers required")
        pairs, disputes, answer_pairs = [], [], []
        for mode in self.corpora:
            for qid in self.queries:
                a, b = (self.get(r, mode, qid) for r in (first, second))
                if not a["complete"] or not b["complete"]:
                    continue
                answer_pairs.append((a["answerable"], b["answerable"]))
                for fid in sorted(a["grades"].keys() & b["grades"].keys()):
                    x, y = a["grades"][fid], b["grades"][fid]
                    pairs.append((x, y))
                    if x != y:
                        disputes.append({"mode": mode, "qid": qid, "fact_id": fid, "reviewer_a": first, "grade_a": x, "reviewer_b": second, "grade_b": y})
                if a["grades"].keys() != b["grades"].keys() or a["answerable"] != b["answerable"]:
                    disputes.append({"mode": mode, "qid": qid, "fact_id": "QUESTION_OR_COVERAGE", "reviewer_a": first, "reviewer_b": second})
        result = {"status": "EVALUATED" if pairs else "NOT_EVALUATED", "paired_candidates": len(pairs), "paired_questions": len(answer_pairs),
                  "candidate_agreement": sum(x == y for x, y in pairs) / len(pairs) if pairs else None,
                  "answerability_agreement": sum(x == y for x, y in answer_pairs) / len(answer_pairs) if answer_pairs else None,
                  "quadratic_weighted_kappa": weighted_kappa(pairs), "disputes": len(disputes),
                  "uncertainty": "Descriptive only; candidates within families are not independent"}
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
        write(output / "agreement.json", result)
        table(output / "adjudication_queue.csv", disputes, ["mode", "qid", "fact_id", "reviewer_a", "grade_a", "reviewer_b", "grade_b"])
        return result

    def adjudicate(self, first, second, signed):
        """Import an actual human's complete decision; never average conflicts."""
        reviewer = human_id(signed["reviewer_id"])
        if len({human_id(first), human_id(second), reviewer}) != 3:
            raise ValueError("Adjudication requires a third human reviewer")
        mode, qid = signed["mode"], signed["qid"]
        self.check_access(qid, self.queries[qid]["split"])
        a, b = (self.get(r, mode, qid) for r in (first, second))
        if not a["complete"] or not b["complete"]:
            raise ValueError("Both independent reviews must be complete")
        if not set(a["grades"]) | set(b["grades"]) <= set(signed["grades"]):
            raise ValueError("Adjudication must cover the union of reviewed evidence")
        if not signed.get("rationale") or any(not signed.get("candidate_rationales", {}).get(fid) for fid in signed["grades"]):
            raise ValueError("Adjudicator rationale required for every candidate and question")
        doc = {**signed, "annotation_method": "INDEPENDENT_HUMAN_ADJUDICATED", "complete": True,
               "source_revision": self.corpora[mode]["corpus_sha256"], "reviewed_at": datetime.now(timezone.utc).isoformat(),
               "independent_review_hashes": [digest(a), digest(b)]}
        validate_qrels([doc], self.corpora[mode]["fact_ids"])
        self.save(doc)


def weighted_kappa(pairs):
    if not pairs:
        return None
    left, right = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    observed = sum((x-y)**2 / 9 for x, y in pairs) / len(pairs)
    expected = sum((x-y)**2 / 9 * left[x] * right[y] for x in range(4) for y in range(4)) / len(pairs)**2
    return 1-observed/expected if expected else None


def interactive(session, reviewer, mode, phase):
    """Each edit commits immediately; Ctrl-C/quit preserves drafts."""
    for qid, query in session.queries.items():
        if query["split"] != phase or session.get(reviewer, mode, qid)["complete"]:
            continue
        session.check_access(qid, phase)
        print(f"\n{qid} | {query['question']} | {mode}")
        print("Commands: list, show FACT_ID, open FACT_ID, source FACT_ID, search TEXT,")
        print("grade FACT_ID 0..3 REASON, answer yes/no REASON, finish, skip, quit")
        while True:
            line = input("> ").strip()
            if line == "quit":
                return
            if line == "skip":
                break
            try:
                cmd, _, rest = line.partition(" ")
                if cmd == "list":
                    doc = session.get(reviewer, mode, qid)
                    for fid in session.pool.get((mode, qid), []):
                        print(fid, "DONE" if fid in doc["grades"] else "UNREVIEWED", session.catalog[(mode, fid)]["statement"])
                elif cmd == "show":
                    print(json.dumps(session.blind_candidate(mode, rest), ensure_ascii=False, indent=2))
                elif cmd == "open":
                    webbrowser.open(session.snapshot(mode, rest).as_uri())
                elif cmd == "source":
                    url = session.catalog[(mode, rest)]["source_url"]
                    if url.startswith(("https://", "http://")):
                        webbrowser.open(url)
                elif cmd == "search":
                    for (tier, fid), row in session.catalog.items():
                        if tier == mode and rest.casefold() in row["statement"].casefold():
                            print(fid, row["statement"])
                elif cmd == "grade":
                    fid, grade, reason = rest.split(" ", 2)
                    session.grade(reviewer, mode, qid, fid, int(grade), reason, phase)
                elif cmd == "answer":
                    value, reason = rest.split(" ", 1)
                    if value not in {"yes", "no"}:
                        raise ValueError("Use answer yes/no REASON")
                    session.question(reviewer, mode, qid, value == "yes", reason, phase)
                elif cmd == "finish":
                    session.finish(reviewer, mode, qid, phase)
                    break
                else:
                    raise ValueError("Unknown command")
            except (ValueError, KeyError) as error:
                print(str(error))


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("command", choices=["review", "export", "agreement", "adjudicate", "status"])
    parser.add_argument("--db", type=Path, default=ROOT / ".runtime/rag_research/human_annotations.sqlite")
    parser.add_argument("--reviewer")
    parser.add_argument("--second-reviewer")
    parser.add_argument("--mode", choices=["reference", "published"], default="reference")
    parser.add_argument("--phase", choices=["development", "validation", "test"], default="development")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--signed-decision", type=Path)
    args = parser.parse_args()
    session = ReviewSession(args.db)
    if args.command == "status":
        docs = [json.loads(r[0]) for r in session.db.execute("SELECT document FROM reviews")]
        print(json.dumps({"human_questions_completed": sum(d["complete"] for d in docs), "drafts": sum(not d["complete"] for d in docs), "status": "NOT_EVALUATED" if not docs else "IN_PROGRESS"}))
    elif args.command == "review":
        interactive(session, human_id(args.reviewer or ""), args.mode, args.phase)
    elif args.command == "export":
        print(session.export(human_id(args.reviewer or ""), args.output))
    elif args.command == "agreement":
        print(session.agreement(args.reviewer or "", args.second_reviewer or "", args.output))
    else:
        session.adjudicate(args.reviewer or "", args.second_reviewer or "", json.loads(args.signed_decision.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
