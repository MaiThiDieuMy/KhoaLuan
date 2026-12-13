from __future__ import annotations

from pathlib import Path

from app.services.rag.retrieval import is_substantive_advisory_text, strip_navigation_chrome
from pipelines.knowledge.sync_archive_clean import (
    ExistingArchiveDocument,
    plan_archive_clean,
    scan_clean_files,
)
from pipelines.knowledge.verify_archive_clean import ArchiveDocumentState, find_consistency_issues


def test_navigation_suffix_does_not_discard_agricultural_text() -> None:
    text = "Trong mua mua co the giam so lan tuoi. Ban can dang nhap de tiep tuc."
    assert strip_navigation_chrome(text) == "Trong mua mua co the giam so lan tuoi."
    assert is_substantive_advisory_text(text)


def test_timeout_only_text_is_not_retrievable() -> None:
    assert not is_substantive_advisory_text("Tong luot truy cap. Thoi gian cho: 60")


def test_archive_clean_scan_reports_empty_without_stopping_other_files(tmp_path: Path) -> None:
    (tmp_path / "good.txt").write_text("Huong dan tuoi rau theo tinh trang dat.", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    scan = scan_clean_files(tmp_path, {})
    assert [item.path.name for item in scan.valid] == ["good.txt"]
    assert {item["path"] for item in scan.errors} == {"empty.txt"}


def test_archive_clean_plan_handles_reuse_new_change_delete_and_resume(tmp_path: Path) -> None:
    (tmp_path / "same.txt").write_text("Noi dung giu nguyen.", encoding="utf-8")
    (tmp_path / "new.txt").write_text("Tai lieu moi.", encoding="utf-8")
    (tmp_path / "resume.txt").write_text("Tai lieu can resume.", encoding="utf-8")
    first = scan_clean_files(tmp_path, {})
    same_hash = next(item.content_hash for item in first.valid if item.path.name == "same.txt")
    resume_hash = next(item.content_hash for item in first.valid if item.path.name == "resume.txt")
    old_hash = "old-hash"
    existing = [
        ExistingArchiveDocument("same-id", same_hash, "ready"),
        ExistingArchiveDocument("changed-id", old_hash, "ready"),
        ExistingArchiveDocument("resume-id", resume_hash, "failed"),
    ]
    plan = plan_archive_clean(first, existing, ingest=True)
    assert plan.reused_ids == {"same-id", "resume-id"}
    assert plan.new_hashes == {next(item.content_hash for item in first.valid if item.path.name == "new.txt")}
    assert plan.retired_ids == {"changed-id"}
    assert plan.queue_ids == {"resume-id"}

    # A changed file creates a new hash and retires the previous document;
    # failed/queued documents are eligible for a later resume command.
    (tmp_path / "same.txt").write_text("Noi dung da thay doi.", encoding="utf-8")
    second = scan_clean_files(tmp_path, {})
    changed_plan = plan_archive_clean(
        second,
        [
            ExistingArchiveDocument("same-id", same_hash, "ready", frozenset({"same.txt"})),
            ExistingArchiveDocument("resume-id", resume_hash, "failed"),
        ],
        ingest=True,
    )
    assert changed_plan.new_hashes
    assert changed_plan.changed_hashes <= changed_plan.new_hashes
    assert len(changed_plan.changed_hashes) == 1
    assert changed_plan.retired_ids == {"same-id"}
    assert changed_plan.queue_ids == {"resume-id"}


def test_same_hash_two_paths_stays_live_when_one_copy_is_deleted(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("Noi dung trung lap.", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "b.txt").write_text("Noi dung trung lap.", encoding="utf-8")
    first = scan_clean_files(tmp_path, {})
    content_hash = first.valid[0].content_hash
    existing = [ExistingArchiveDocument("shared-id", content_hash, "ready", frozenset({"a.txt", "nested/b.txt"}))]
    (tmp_path / "a.txt").unlink()
    second = scan_clean_files(tmp_path, {})
    plan = plan_archive_clean(second, existing, ingest=True)
    assert plan.live_ids == {"shared-id"}
    assert plan.retired_ids == set()
    assert plan.reused_ids == {"shared-id"}


def test_verifier_detects_partial_postgres_qdrant_state_without_claiming_success() -> None:
    documents = [
        ArchiveDocumentState("ready-missing", "ready", "archive_clean", 1, True),
        ArchiveDocumentState("removed-still-active", "ready", "archive_clean_removed", 1, True),
        ArchiveDocumentState("version-mismatch", "ready", "archive_clean", 2, True),
    ]
    vectors = [
        {"document_id": "removed-still-active", "is_active": True, "retrieval_scope": "archive_clean", "version": 1},
        {"document_id": "version-mismatch", "is_active": True, "retrieval_scope": "archive_clean", "version": 1},
        {"document_id": "orphan", "is_active": True, "retrieval_scope": "archive_clean", "version": 1},
    ]
    issues = find_consistency_issues(documents, vectors)
    assert issues["ready_without_active_vector"] == ["ready-missing"]
    assert issues["active_vector_for_nonready_or_removed_document"] == ["removed-still-active"]
    assert issues["active_vector_version_mismatch"] == ["version-mismatch"]
    assert issues["orphan_active_vector"] == ["orphan"]
