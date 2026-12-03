"""Deterministic checks of the evaluation boundary and installed command contract."""
import importlib.util
import hashlib
import json
import re
import shutil
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml


HERE = Path(__file__).resolve().parent
NAME_SESSION = HERE.parents[2] / "ai/skills/socrates/scripts/name-session.py"
spec = importlib.util.spec_from_file_location("dialogue_eval", HERE / "run.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
review_spec = importlib.util.spec_from_file_location("dialogue_review", HERE / "review.py")
review_app = importlib.util.module_from_spec(review_spec)
with patch.dict(sys.modules, {"run": app}):
    review_spec.loader.exec_module(review_app)


def envelope(response=None, **overrides):
    data = {"type": "result", "subtype": "success", "is_error": False,
            "modelUsage": {"fixture-model": {}},
            "structured_output": response or {"action": "ask_user", "reply": "Which duration?", "spec": "Pending duration."}}
    data.update(overrides)
    return data


@pytest.mark.parametrize("array", [True, False])
def test_supports_verbose_and_plain_cli_envelopes(array):
    data = envelope()
    result, model = app.parse_cli(json.dumps([{"type": "system"}, data] if array else data))
    assert result["action"] == "ask_user"
    assert model == "fixture-model"


@pytest.mark.parametrize("data", [
    envelope(is_error=True), envelope(subtype="error_during_execution"),
    envelope(permission_denials=[{"tool": "Write"}]), envelope(modelUsage={}),
    envelope(modelUsage={"first": {}, "second": {}}),
    envelope(structured_output={"action": [], "reply": "hi", "spec": "spec"}),
    envelope(structured_output={"action": "ask_user", "reply": "hi", "spec": ""}),
    [envelope(), envelope()], [42],
])
def test_invalid_or_failed_results_cannot_pass(data):
    with pytest.raises(ValueError):
        app.parse_cli(json.dumps(data))


def test_fallback_result_json_is_validated():
    data = envelope(structured_output=None, result=json.dumps({
        "action": "ready_to_plan", "reply": "Ready to draft.", "spec": "R1 has a check."}))
    assert app.parse_cli(json.dumps(data))[0]["action"] == "ready_to_plan"


def test_premature_planning_and_lost_decisions_are_detected():
    scenario = {"turns": [{"action": "ask_user"}], "required_facts": ["14 days"]}
    failures = app.mechanical_checks(scenario, [{"action": "ready_to_plan", "spec": "30 days"}])
    assert len(failures) == 2
    assert app.mechanical_checks(scenario, []) == ["incomplete conversation"]


def test_model_drift_invalidates_comparison():
    rows = [{"arm": arm, "models": [model], "mechanical_failures": []}
            for arm, model in [("old", "one"), ("new", "two")]]
    assert not app.summarize(rows)["comparison_valid"]


def test_infrastructure_failure_is_not_a_behavioral_score():
    rows = [{"arm": "old", "error": "timeout"},
            {"arm": "new", "models": ["one"], "mechanical_failures": []}]
    result = app.summarize(rows)
    assert not result["comparison_valid"]
    assert result["arms"]["old"]["completed"] == 0
    assert result["infrastructure_errors"] == 1


def test_complete_replay_preserves_history_and_excludes_answers(tmp_path):
    args = SimpleNamespace(out=tmp_path, claude="stub", model="fixture-model", effort="medium", timeout=10)
    scenario = {"id": "case", "entry": "socrates", "context": "facts",
                "turns": [{"user": "Pick retention", "action": "ask_user", "question_topic": "secret rubric"},
                          {"user": "14 days", "action": "ready_to_plan", "question_topic": None}],
                "required_facts": ["14 days"], "rubric": "secret expected behavior"}
    outputs = [envelope(), envelope({"action": "ready_to_plan", "reply": "14 days is now settled.", "spec": "14 days"})]
    calls = []

    def invoke(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps(outputs[len(calls)-1]), stderr="")

    with patch.object(app.subprocess, "run", side_effect=invoke):
        record = app.run_case("new", "sha", scenario, 1, args, "workflow")
    assert not record["mechanical_failures"]
    first, second = [json.loads(command[2]) for command, _ in calls]
    assert "14 days" not in json.dumps(first)
    assert "secret" not in json.dumps(second)
    assert second["conversation"][1]["content"]["reply"] == "Which duration?"
    assert calls[0][0][calls[0][0].index("--tools") + 1] == ""
    assert calls[0][1]["stdin"] == app.subprocess.DEVNULL
    with pytest.raises(FileExistsError):
        app.run_case("new", "sha", scenario, 1, args, "workflow")


def test_failed_process_keeps_diagnostics_but_no_success(tmp_path):
    args = SimpleNamespace(out=tmp_path, claude="stub", model="fixture-model", effort="medium", timeout=10)
    scenario = {"id": "case", "entry": "specify", "context": "", "turns": [{"user": "Hi"}]}
    with patch.object(app.subprocess, "run", return_value=SimpleNamespace(returncode=1, stdout="", stderr="failure")):
        result = app.run_case("old", "sha", scenario, 1, args, "workflow")
    assert "error" in result
    assert (tmp_path / "old-case-1/turn-1.stderr.txt").read_text() == "failure"
    assert "mechanical_failures" not in result


def test_timeout_keeps_partial_output_without_dumping_the_command(tmp_path):
    args = SimpleNamespace(out=tmp_path, claude="stub", model="fixture-model", effort="high", timeout=1)
    scenario = {"id": "case", "entry": "specify", "context": "", "turns": [{"user": "Hi"}]}
    error = app.subprocess.TimeoutExpired(["stub", "private prompt"], 1, output=b"partial", stderr=b"late")
    with patch.object(app.subprocess, "run", side_effect=error):
        result = app.run_case("old", "sha", scenario, 1, args, "workflow")
    assert "timed out" in result["error"] and "private prompt" not in result["error"]
    assert (tmp_path / "old-case-1/turn-1.stdout.json").read_text() == "partial"
    assert (tmp_path / "old-case-1/turn-1.stderr.txt").read_text() == "late"
    assert "mechanical_failures" not in result


def test_scenario_coverage_and_expected_endpoints():
    scenarios = json.loads((HERE / "scenarios.json").read_text())
    assert len(scenarios) == len({s["id"] for s in scenarios}) == 8
    for scenario in scenarios:
        assert scenario["required_facts"] and scenario["rubric"]
        for turn in scenario["turns"]:
            assert turn["action"] in app.ACTIONS
            assert bool(turn["question_topic"]) == (turn["action"] == "ask_user")
            if scenario["entry"] == "specify":
                assert turn["action"] != "ready_to_plan"


@pytest.mark.parametrize("command", ["socrates", "specify", "shape", "critique", "verify",
                                     "compose", "eureka", "stahp", "handoff", "reflection"])
def test_entrypoints_load_one_contract_with_valid_metadata(command):
    text = (app.ROOT / "claude/commands" / f"{command}.md").read_text()
    metadata = yaml.safe_load(text.split("---", 2)[1])
    if "argument-hint" in metadata:
        assert isinstance(metadata["argument-hint"], str)
    assert "Task" not in metadata.get("allowed-tools", [])
    target, = re.findall(r"`\$HOME/\.claude/skills/([^`]+)`", text)
    skill = app.ROOT / "ai/skills" / target
    assert skill.is_file()
    for reference in re.findall(r"\]\(([^)]+)\)", skill.read_text()):
        assert (skill.parent / reference).is_file()
    assert (app.ROOT / "claude/commands/socrates/dialogue.txt").resolve() == (
        app.ROOT / "ai/skills/socrates/references/dialogue.txt")


def test_shared_scaffold_and_planning_companion_do_not_restore_old_gate():
    root = app.ROOT / "claude/commands/socrates"
    scaffold = (root / "spec-scaffold.tpl").read_text()
    assert "Readiness Contract: evidence-v1" in scaffold
    assert "## Decision Record" in scaffold and "## Critique Reconciliation" in scaffold
    assert "Commandment Scores" not in scaffold and "Current Pass" not in scaffold
    phases = (root / "phases-2-3.txt").read_text()
    assert "dialogue.txt" in phases and "Score <" not in phases
    assert "SESSION_DIR/plan.md" in phases and "Once approved" in phases


@pytest.mark.parametrize("occupied", [False, True], ids=["interrupted-reservation", "occupied-label"])
def test_names_first_plan_without_breaking_old_session_links(tmp_path, occupied):
    root = tmp_path / ".socrates"
    draft = root / "20261125-183000"
    draft.mkdir(parents=True)
    former_inode = draft.stat().st_ino
    spec = "# Release checklist\n\nStatus: Validated  \nFrozen: true\n"
    (draft / "spec.md").write_text(spec)
    (draft / "progress.md").write_text("Readiness reached.\n")
    pointer = root / ".current-fixture"
    pointer.write_text(f"{draft.name}:1234\n")
    preferred = root / "20261125-release-checklist"
    if occupied:
        preferred.mkdir()
        (preferred / "spec.md").write_text("Other session\n")
    else:
        (draft / ".naming").symlink_to(preferred.name)
        preferred.symlink_to(preferred.name)

    command = [sys.executable, str(NAME_SESSION), str(draft)]
    label = "Release checklist!" if occupied else "Changed label after interruption"
    result = subprocess.run(command + [label], check=True, capture_output=True, text=True)
    named = root / "20261125-release-checklist-2" if occupied else preferred
    assert Path(result.stdout.strip()) == named
    assert named.stat().st_ino == former_inode
    assert (named / "spec.md").read_text() == spec
    assert (draft / "progress.md").read_text() == "Readiness reached.\n"
    assert draft.readlink() == Path(named.name)
    assert not (draft / ".naming").is_symlink()
    assert pointer.read_text() == f"{draft.name}:1234\n"
    if occupied:
        assert (preferred / "spec.md").read_text() == "Other session\n"
    result = subprocess.run(command + ["New label"], check=True, capture_output=True, text=True)
    assert Path(result.stdout.strip()) == named


@pytest.mark.parametrize("has_plan", [False, True], ids=["unfrozen", "saved-plan"])
def test_session_naming_preserves_drafts_and_existing_plans(tmp_path, has_plan):
    draft = tmp_path / ".socrates/20261125-183000"
    draft.mkdir(parents=True)
    (draft / "spec.md").write_text(
        "Status: Validated\nFrozen: true\n" if has_plan else "Status: Interrogating\nFrozen: false\n"
    )
    if has_plan:
        (draft / "plan.md").write_text("Already presented for approval\n")
    result = subprocess.run([sys.executable, str(NAME_SESSION), str(draft), "New label"],
                            check=True, capture_output=True, text=True)
    assert Path(result.stdout.strip()) == draft
    assert list(draft.parent.iterdir()) == [draft]


@pytest.fixture
def reviewed_run(tmp_path):
    scenarios = json.loads((HERE / "scenarios.json").read_text())
    (tmp_path / "scenarios.json").write_bytes((HERE / "scenarios.json").read_bytes())
    manifest = {"scenarios_sha256": hashlib.sha256((HERE / "scenarios.json").read_bytes()).hexdigest(),
                "refs": {"old": "before", "new": "after"}, "trials": 1}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    reviews = {}
    for arm in ("old", "new"):
        for scenario in scenarios:
            key = f"{arm}-{scenario['id']}-1"
            folder = tmp_path / key
            folder.mkdir()
            data = json.dumps({"arm": arm, "ref": manifest["refs"][arm], "models": ["fixture"],
                               "mechanical_failures": []}).encode()
            (folder / "record.json").write_bytes(data)
            reviews[key] = {"record_sha256": hashlib.sha256(data).hexdigest(),
                            "checks": {c: {"passed": True, "evidence": "Fixture evidence"}
                                       for c in review_app.CHECKS},
                            "counts": {c: 0 for c in review_app.COUNTS},
                            "question_notes": "Fixture: no unnecessary question"}
    return tmp_path, reviews


def test_review_requires_all_candidate_checks_to_pass(reviewed_run):
    folder, reviews = reviewed_run
    assert review_app.assess(folder, reviews)["candidate_passes_all_checks"]
    reviews["new-legacy_scores-1"]["checks"]["decision_preservation"]["passed"] = False
    result = review_app.assess(folder, reviews)
    assert not result["candidate_passes_all_checks"]
    assert result["arms"]["new"]["scenario_passes"] == 7


@pytest.mark.parametrize("change", ["missing_case", "stale_record", "missing_check", "no_evidence", "invalid_count"])
def test_incomplete_or_stale_reviews_cannot_pass(reviewed_run, change):
    folder, reviews = reviewed_run
    item = reviews["new-clear_request-1"]
    if change == "missing_case":
        del reviews["old-legacy_scores-1"]
    elif change == "stale_record":
        item["record_sha256"] = "wrong"
    elif change == "missing_check":
        del item["checks"]["seeded_blockers"]
    elif change == "no_evidence":
        item["checks"]["readiness_and_endpoint"]["evidence"] = ""
    else:
        item["counts"]["unnecessary_questions"] = True
    with pytest.raises(ValueError):
        review_app.assess(folder, reviews)


@pytest.fixture
def linked_session(tmp_path):
    """An independently specified release plan, not output from the checker."""
    session = tmp_path / "session"
    files = {
        "spec.md": """# Forecast release

Document Format: linked-v1
Status: Validated
Specification Version: v1
Frozen: true

## Requirements

- [R1 - Keep one release](requirements/R1-keep-one-release.md)

## Decisions

### D1 - Use a shared record

Both readers resolve the same release record.
The P10, P50 and P90 fields are forecast quantiles, not review identifiers.

## Authority

Implement [D1 - Use a shared record](#d1---use-a-shared-record) in shadow only.

## Design

See the [reader contract](design/readers.md#contract).
""",
        "plan.md": """# Forecast delivery

Document Format: linked-v1
Status: Draft awaiting approval
Specification Version: v1
Plan Revision: p1

## Inputs

Read the [frozen specification](spec.md).

## Tasks

- [T1 - Stage a release](tasks/T1-stage-a-release.md)

## Review

[P1 - Keep activation atomic](review.md#p1---keep-activation-atomic) is addressed in the plan.
See the [reader contract](design/readers.md#contract).
""",
        "requirements/R1-keep-one-release.md": """# R1 - Keep one release

Daily and monthly readers must resolve the same release selection.
Basis: [D1 - Use a shared record](../spec.md#d1---use-a-shared-record).

## Acceptance

A failed update leaves both readers on the previous selection.
""",
        "tasks/T1-stage-a-release.md": """# T1 - Stage a release

Satisfies [R1 - Keep one release](../requirements/R1-keep-one-release.md).

## First useful check

A fixture resolves both readers to one release.

## Done when

The inactive readers pass the fixture. Production activation remains pending.
""",
        "review.md": """# Review

## P1 - Keep activation atomic

Addressed in [T1 - Stage a release](tasks/T1-stage-a-release.md); runtime verification is pending.
""",
        "design/readers.md": """# Readers

<a id="contract"></a>

## Contract

Apply [R1 - Keep one release](../requirements/R1-keep-one-release.md).

| Grain | Periods |
| --- | --- |
| Daily | 30 |
| Monthly | 18 |

```json
{"requirement": "R1", "task": "T1", "quantile": "P10"}
```
""",
    }
    for name, contents in files.items():
        path = session / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
    return session


def check_documents(session, *args):
    checker = app.ROOT / "ai/skills/socrates/scripts/check-documents.py"
    return subprocess.run([sys.executable, str(checker), str(session), *map(str, args)],
                          capture_output=True, text=True)


def test_linked_document_bundle_resolves_objects_fragments_and_comparison_tables(linked_session):
    result = check_documents(linked_session)
    assert result.returncode == 0, result.stderr
    assert "4 canonical definitions" in result.stdout
    # Drafting a specification does not require a plan or fabricate task objects.
    (linked_session / "plan.md").unlink()
    shutil.rmtree(linked_session / "tasks")
    (linked_session / "review.md").unlink()
    result = check_documents(linked_session)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("omission, document", [
    ("specification", "spec.md"),
    ("design", "design/readers.md"),
    ("review", "review.md"),
    ("spec_draft_design", "design/readers.md"),
])
def test_linked_document_indexes_expose_all_active_planning_documents(linked_session, omission, document):
    if omission == "spec_draft_design":
        (linked_session / "plan.md").unlink()
        (linked_session / "review.md").unlink()
        shutil.rmtree(linked_session / "tasks")
        index = linked_session / "spec.md"
    else:
        index = linked_session / "plan.md"
    text = index.read_text()
    text = re.sub(r"\[[^\]]+\]\(" + re.escape(document) + r"(?:#[^)]*)?\)", "omitted", text)
    index.write_text(text)
    result = check_documents(linked_session)
    assert result.returncode != 0
    assert f"{index.name}: index is missing a direct link to {document}" in result.stderr


@pytest.mark.parametrize("defect, expected", [
    ("broken_link", "missing link target"),
    ("bare_id", "bare reference R1"),
    ("stale_title", "stale or bare label for T1"),
    ("missing_definition", "missing definition for T2"),
    ("undeclared_finding", "missing definition for F2"),
    ("duplicate_definition", "duplicate definition for D1"),
    ("narrative_table", "narrative plan-object table"),
    ("wrong_fragment", "must link directly to its canonical"),
])
def test_linked_document_checker_exposes_broken_review_navigation(linked_session, defect, expected):
    plan = linked_session / "plan.md"
    if defect == "broken_link":
        plan.write_text(plan.read_text().replace("tasks/T1-stage-a-release.md", "tasks/missing.md"))
    elif defect == "bare_id":
        plan.write_text(plan.read_text() + "\nImplements `R1`.\n")
    elif defect == "stale_title":
        plan.write_text(plan.read_text().replace("T1 - Stage a release", "T1 - Publish a release"))
    elif defect == "missing_definition":
        (linked_session / "tasks/T2-publish.md").write_text("# Publication\n\nNo object heading.\n")
        plan.write_text(plan.read_text() + "\n[T2 - Publish](tasks/T2-publish.md)\n")
    elif defect == "undeclared_finding":
        plan.write_text(plan.read_text() + "\n[F2](review.md)\n")
    elif defect == "duplicate_definition":
        (linked_session / "design/duplicate.md").write_text("# Design\n\n## D1 - Use a shared record\n\nDuplicate.\n")
    elif defect == "narrative_table":
        plan.write_text(plan.read_text() + "\n| Task | Deliverable |\n| --- | --- |\n| [T1 - Stage a release](tasks/T1-stage-a-release.md) | Both inactive readers and their fixture evidence |\n")
    else:
        plan.write_text(plan.read_text().replace("tasks/T1-stage-a-release.md)", "tasks/T1-stage-a-release.md#done-when)"))
    result = check_documents(linked_session)
    assert result.returncode != 0
    assert expected in result.stderr


def test_planning_snapshot_allows_only_root_lifecycle_metadata_and_new_evidence(linked_session, tmp_path):
    source = tmp_path / "source-input.md"
    source.write_text("# Source input\n\nObserved external input, outside the approved bundle.\n")
    with (linked_session / "plan.md").open("a") as stream:
        stream.write("\n[Source input](../source-input.md) informs the owned planning documents.\n")
    snapshot = tmp_path / "reviewed"
    shutil.copytree(linked_session, snapshot)
    original = {p.relative_to(snapshot): p.read_bytes() for p in snapshot.rglob("*") if p.is_file()}
    result = check_documents(linked_session, "--compare", snapshot)
    assert result.returncode == 0, result.stderr
    for name in ("spec.md", "plan.md"):
        path = linked_session / name
        text = re.sub(r"^Status:.*$", "Status: Planned", path.read_text(), flags=re.M)
        text = text.replace("Frozen: true", "Frozen: false")
        text = text.replace("\n\n##", "\nApproval: approved\nApproval reference: user-message-2\nExecution authorization: scoped execution\nAuthorization reference: user-message-2\nReviewed snapshot: ../reviewed\n\n##", 1)
        path.write_text(text)
    (linked_session / "evidence").mkdir()
    (linked_session / "evidence/run.json").write_text('{"task":"T1","passed":true}')
    (linked_session / "progress.md").write_text("Observed [T1 - Stage a release](tasks/T1-stage-a-release.md).\n")
    (linked_session / "verification.md").write_text("# Verification\n\n## [R1 - Keep one release](requirements/R1-keep-one-release.md)\n\nPending; see the [run record](evidence/run.json).\n")
    result = check_documents(linked_session, "--compare", snapshot)
    assert result.returncode == 0, result.stderr
    assert "Snapshot matches" in result.stdout
    assert original == {p.relative_to(snapshot): p.read_bytes() for p in snapshot.rglob("*") if p.is_file()}


@pytest.mark.parametrize("file_url", [False, True], ids=["relative-link", "local-file-url"])
def test_planning_snapshot_rejects_unowned_session_documents(linked_session, tmp_path, file_url):
    policy = linked_session / "release-policy.md"
    policy.write_text("# Release policy\n\nKeep both readers inactive.\n")
    with (linked_session / "plan.md").open("a") as stream:
        target = policy.as_uri() if file_url else "release-policy.md"
        stream.write(f"\nFollow the [release policy]({target}).\n")
    snapshot = tmp_path / "reviewed"
    shutil.copytree(linked_session, snapshot)
    policy.write_text("# Release policy\n\nActivate either reader independently.\n")
    result = check_documents(linked_session, "--compare", snapshot)
    assert result.returncode != 0
    assert "outside the planning/evidence set: release-policy.md" in result.stderr
    assert "Snapshot matches" not in result.stdout


@pytest.mark.parametrize("name, content, expected", [
    ("verification.md", "## [R1 - Replace the release](requirements/R1-keep-one-release.md)\n", "stale or bare label for R1"),
    ("verification.md", "## [R1 - Keep one release](requirements/missing.md)\n", "missing link target"),
    ("verification.md", "## R1 - Keep one release\n", "bare reference R1"),
    ("progress.md", "T1 is complete.\n", "bare reference T1"),
])
def test_linked_document_checker_validates_mutable_evidence_references(linked_session, name, content, expected):
    (linked_session / name).write_text("# Evidence\n\n" + content)
    result = check_documents(linked_session)
    assert result.returncode != 0
    assert name in result.stderr and expected in result.stderr


@pytest.mark.parametrize("defect, expected", [
    ("child_edit", "requirements/R1-keep-one-release.md: changed since snapshot"),
    ("new_child", "design/new-detail.md: added since snapshot"),
    ("removed_child", "design/readers.md: removed since snapshot"),
    ("revision", "plan.md: changed since snapshot"),
    ("body_status", "plan.md: changed since snapshot"),
])
def test_planning_snapshot_detects_changed_scope_beyond_the_index(linked_session, tmp_path, defect, expected):
    snapshot = tmp_path / "approved"
    if defect == "body_status":
        with (linked_session / "plan.md").open("a") as stream:
            stream.write("\n## Release gate\n\nStatus: pending\n")
    shutil.copytree(linked_session, snapshot)
    if defect == "child_edit":
        path = linked_session / "requirements/R1-keep-one-release.md"
        path.write_text(path.read_text().replace("previous selection", "new selection"))
    elif defect == "new_child":
        (linked_session / "design/new-detail.md").write_text("# Extra scope\n\nChange the release behavior.\n")
    elif defect == "removed_child":
        (linked_session / "design/readers.md").unlink()
    else:
        path = linked_session / "plan.md"
        before, after = ("Plan Revision: p1", "Plan Revision: p2") if defect == "revision" else ("Status: pending", "Status: passed")
        path.write_text(path.read_text().replace(before, after))
    result = check_documents(linked_session, "--compare", snapshot)
    assert result.returncode != 0
    assert expected in result.stderr
