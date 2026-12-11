"""Step 07: the plan, draft and verify stages, the frozen v0 and the `papertrail draft` command.

Offline: every model answer comes from FakeLLM (tests/fake_llm.py). The run is built directly in the archive
(sources, evidence, a chosen idea), as `papertrail scout` and `papertrail ideate` would leave it. Word budgets
are shrunk through the stage options so that the canned texts stay short."""

from __future__ import annotations

import io
import json
import re
import shutil
import threading
import time
from typing import Any

import pytest

from papertrail import cli, config, llm
from papertrail.draft_command import run_draft_command
from papertrail.llm import LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.draft import (
    DRAFT_FILE,
    DRAFT_REPORT_FILE,
    DraftError,
    DraftOptions,
    format_problems,
    run_draft,
)
from papertrail.nodes.intake import start_run
from papertrail.nodes.plan import PLAN_FILE, PLAN_REPORT_FILE, PlanOptions, read_plan, run_plan
from papertrail.nodes.verify import (
    SUPPORT_AUDIT_FILE,
    VERIFY_REPORT_FILE,
    VerifyOptions,
    run_verify,
)
from papertrail.schemas import (
    BODY_SECTION_NAMES,
    PLAN_SECTION_FIELDS,
    Brief,
    CallRecord,
    DraftVersion,
    Evidence,
    Idea,
    IdeaChoice,
    PaperPlan,
    Source,
    contract_context,
)
from papertrail.store import CALLS_FILE, ArtifactExistsError, RunStore, read_jsonl
from papertrail.text import split_sentences
from tests.fake_llm import FakeLLM
from tests.samples import SHA, T0, make_idea, make_novelty, make_source
from tests.test_scout import CAPS

BRIEF = Brief(
    task_id="DEV-01",
    area="Short-horizon Bitcoin direction forecasting with machine learning",
    year_from=2018,
    constraints=["Public data only"],
)
ABSTRACTS = {
    1: "We train an LSTM on daily Bitcoin prices and reach an accuracy of 54.3% on 1,000 test days. Weekly "
    "horizons show no gain over a random walk.",
    2: "Sentiment features from 2,500 tweets improve directional accuracy by 3.2 points over technical "
    "indicators alone.",
    3: "A survey of 40 papers finds that most studies evaluate on a single chronological split.",
}
QUOTES = {
    "E01-1": ("S01", "reach an accuracy of 54.3% on 1,000 test days"),
    "E01-2": ("S01", "Weekly horizons show no gain over a random walk."),
    "E02-1": ("S02", "Sentiment features from 2,500 tweets improve directional accuracy by 3.2 points"),
    "E03-1": ("S03", "most studies evaluate on a single chronological split"),
}
BUDGETS = {name: (20, 60) for name in BODY_SECTION_NAMES}
PLAN_OPTIONS = PlanOptions(word_budgets=BUDGETS)
DRAFT_OPTIONS = DraftOptions(abstract_budget=(15, 45))
TITLES = {
    "introduction": "Introduction",
    "related_work": "Related Work",
    "methodology": "Methodology",
    "experiments": "Experiments",
    "conclusion": "Conclusion",
}


# =========================================================================== the run
def chosen_store(*, forbidden: bool = False) -> RunStore:
    """A run with sources S01-S04 (S04 without abstract), evidence E01-1 ... E03-1 and a chosen idea whose
    closest prior work is S01 and S03."""
    store = start_run(BRIEF, mode="full")
    sources = [
        make_source(n, abstract=ABSTRACTS[n], title=f"Paper {n} on Bitcoin direction") for n in (1, 2, 3)
    ]
    sources.append(make_source(4, abstract=None, read_level="metadata", title="Paper 4 without abstract"))
    evidence = [
        Evidence(
            id=eid,
            source_key=key,
            kind="finding",
            quote=quote,
            paraphrase=f"Paraphrase of {eid}.",
            location="abstract",
            verbatim_ok=True,
        )
        for eid, (key, quote) in QUOTES.items()
    ]
    store.write_json("sources.json", sources, schema=list[Source])
    store.write_json("evidence.json", evidence, schema=list[Evidence])
    store.stage_done("scout", input_hash=SHA, outputs=["sources.json"])
    store.stage_done("read", input_hash=SHA, outputs=["evidence.json"])
    status = "likely_already_done" if forbidden else "related_work_exists"
    idea = make_idea(
        gap_evidence_ids=["E01-1", "E03-1"],
        novelty=make_novelty(
            closest_prior=["S01", "S03"],
            status=status,
            score=2 if forbidden else 3,
            rationale="S01 forecasts direction with an LSTM; S03 surveys evaluation practice.",
        ),
    )
    store.write_json("ideas.json", [idea], schema=list[Idea], context=contract_context(evidence=evidence))
    store.stage_done("ideate", input_hash=SHA, outputs=["ideas.json"])
    choice = IdeaChoice(
        idea=idea,
        chosen_by="user" if forbidden else "auto",
        method="choice_option" if forbidden else "auto_rule",
        reason="picked for the test",
        novelty_claim_forbidden=forbidden,
        warnings=["The paper must not claim novelty: present the work as a re-examination."]
        if forbidden
        else [],
        candidates_sha256=SHA,
        chosen_at=T0,
    )
    store.write_json("idea.json", choice, context=contract_context(evidence=evidence))
    store.stage_done("pick_idea", input_hash=SHA, outputs=["idea.json"])
    return store


def claim(text: str, kind: str, *ids: str) -> dict[str, Any]:
    return {"text": text, "kind": kind, "evidence_ids": list(ids)}


def plan_answer(**overrides: list[dict[str, Any]]) -> dict[str, Any]:
    sections = {
        "introduction": [
            claim("An LSTM reached 54.3% accuracy on 1,000 test days.", "literature_fact", "E01-1"),
            claim("Sentiment features improved accuracy by 3.2 points.", "literature_fact", "E02-1"),
            claim("We propose a feature-set ablation.", "proposal"),
            claim("The ablation will isolate each data source.", "proposal"),
        ],
        "related_work": [
            claim("An LSTM reached 54.3% accuracy.", "literature_fact", "E01-1"),
            claim("Weekly horizons showed no gain over a random walk.", "observed_external_result", "E01-2"),
            claim("Most studies evaluate on one chronological split.", "literature_fact", "E03-1"),
            claim("Our ablation differs by comparing sources under one protocol.", "proposal"),
        ],
        "methodology": [
            claim("We will train one model per feature set.", "proposal"),
            claim("Each model uses the same walk-forward protocol.", "proposal"),
            claim("Hyperparameters are tuned inside each training window.", "proposal"),
            claim("Sentiment adds no signal beyond technical indicators.", "hypothesis"),
        ],
        "experiments": [
            claim("We will compare directional accuracy across feature sets.", "planned_experiment"),
            claim("A random walk is the baseline.", "planned_experiment"),
            claim("Each fold reports accuracy and log loss.", "planned_experiment"),
            claim("Sentiment will not improve accuracy.", "hypothesis"),
        ],
        "conclusion": [
            claim("The ablation isolates each source.", "proposal"),
            claim("The result will tell which data to collect.", "proposal"),
            claim("Negative results are informative.", "hypothesis"),
            claim("Code will be public.", "proposal"),
        ],
    }
    sections.update(overrides)
    return {
        "title": "Which public data adds directional signal to Bitcoin forecasts?",
        "terminology": [
            {"concept": "method", "name": "feature-set ablation"},
            {"concept": "metric", "name": "directional accuracy"},
        ],
        "protected_terms": ["LSTM", "directional accuracy"],
        "sections": {
            PLAN_SECTION_FIELDS[name]: {"goal": f"Goal of {name}.", "claims": items}
            for name, items in sections.items()
        },
    }


SECTION_TEXTS = {
    "Introduction": (
        "Bitcoin direction forecasts are widely studied. An LSTM reached an accuracy of 54.3% on 1,000 test "
        "days [@S01]. Sentiment features improved directional accuracy by 3.2 points [@S02].\n\n"
        "We propose a feature-set ablation that compares public data sources under one protocol."
    ),
    "Related Work": (
        "An LSTM on daily prices reached an accuracy of 54.3% on 1,000 test days [@S01]. Weekly horizons "
        "showed no gain over a random walk [@S01]. Most studies evaluate on a single chronological split "
        "[@S03].\n\nOur feature-set ablation differs because it compares every source under one protocol."
    ),
    "Methodology": (
        "We will train one model per feature set on daily data. Each model will use the same walk-forward "
        "protocol, and hyperparameters will be tuned inside each training window only."
    ),
    "Experiments": (
        "We plan to compare directional accuracy across feature sets against a random walk baseline. The "
        "hypothesis is supported if sentiment adds no gain beyond technical indicators."
    ),
    "Conclusion": (
        "This plan isolates the contribution of each public data source. It will show whether sentiment and "
        "on-chain data add directional signal, and the code will be public."
    ),
}
ABSTRACT_TEXT = (
    "Many studies report directional gains for Bitcoin. We plan a feature-set ablation that compares "
    "technical, sentiment and on-chain inputs under one protocol, measured by directional accuracy against a "
    "random walk."
)


def section_of(request: llm.BackendRequest) -> str:
    return re.search(r"^Section to write: (.+)$", request.messages[0][1], flags=re.M).group(1)  # type: ignore[union-attr]


def section_writer(texts: dict[str, str] | None = None):
    texts = {**SECTION_TEXTS, **(texts or {})}

    def answer(request: llm.BackendRequest) -> str:
        return texts[section_of(request)]

    return answer


def items_of(request: llm.BackendRequest) -> list[tuple[str, str]]:
    """(item id, sentence) of a support_audit request."""
    return re.findall(r"^Item (\S+)\nSentence: (.+)$", request.messages[0][1], flags=re.M)


def auditor(request: llm.BackendRequest) -> dict[str, Any]:
    """'WRONG' in a sentence -> unsupported, 'NARROW' -> partial, 'OPPOSITE' -> contradicted, else
    supported."""
    verdicts = []
    for item_id, sentence in items_of(request):
        if "WRONG" in sentence:
            verdict = "unsupported"
        elif "OPPOSITE" in sentence:
            verdict = "contradicted"
        elif "NARROW" in sentence:
            verdict = "partial"
        else:
            verdict = "supported"
        verdicts.append({"item_id": item_id, "verdict": verdict, "reason": f"Judged {verdict} for the test."})
    return {"items": verdicts}


def problems_of(request: llm.BackendRequest) -> list[tuple[str, str]]:
    """(problem id, sentence) of a repair request."""
    return re.findall(r"^(P\d+)\nSentence: (.+)$", request.messages[0][1], flags=re.M)


def repairer(rewrites: dict[str, str | None]):
    """Rewrite a problem sentence that contains a key of ``rewrites`` (None: delete it)."""

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        items = []
        for problem_id, sentence in problems_of(request):
            new = next((text for marker, text in rewrites.items() if marker in sentence), None)
            if new is None:
                items.append({"item_id": problem_id, "action": "delete", "text": None})
            else:
                items.append({"item_id": problem_id, "action": "rewrite", "text": new})
        return {"items": items}

    return answer


def answers(**overrides: Any) -> FakeLLM:
    outputs: dict[str, Any] = {
        "plan": plan_answer(),
        "section_write": section_writer(),
        "abstract_write": ABSTRACT_TEXT,
        "support_audit": auditor,
        "repair": repairer({}),
    }
    outputs.update(overrides)
    return FakeLLM(outputs)


def make_gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(backend=fake, capabilities=CAPS, sleep=lambda _s: None, warn=lambda _m: None)


def prompts_sent(fake: FakeLLM) -> list[str]:
    return [request.prompt_id for request in fake.requests]


def to_v0(store: RunStore, fake: FakeLLM):
    gateway = make_gateway(fake)
    run_plan(store, gateway, PLAN_OPTIONS)
    run_draft(store, gateway, DRAFT_OPTIONS)
    return run_verify(store, gateway)


def failures() -> list[dict[str, Any]]:
    return read_jsonl(config.failures_file(), missing_ok=True)


# =========================================================================== plan
def test_plan_writes_plan_json_and_shows_the_novelty_check():
    store = chosen_store()
    fake = answers()
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert prompts_sent(fake) == ["plan"] and not result.reused
    prompt = fake.requests[0].messages[0][1]
    assert '"status": "related_work_exists"' in prompt and "S03 surveys evaluation practice" in prompt
    assert '"title": "Paper 3 on Bitcoin direction"' in prompt  # the closest prior work with its title
    assert "S04" not in prompt  # a source without evidence cannot be cited, so it is not listed
    assert 'E02-1 | S02 | finding | Paraphrase of E02-1. | "Sentiment features' in prompt
    assert "Results the user has actually obtained: none" in prompt
    plan = read_plan(store)
    assert [c.id for c in plan.sections["experiments"].claims] == [f"experiments-c{n}" for n in range(1, 5)]
    assert plan.sections["related_work"].word_budget == (20, 60)
    assert plan.protected_terms == ["LSTM", "directional accuracy"]
    assert store.read_manifest().stage_status["plan"].status == "done"
    again = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert again.reused and len(fake.requests) == 1


def test_a_claim_with_an_unknown_evidence_id_is_re_asked_once_and_then_dropped():
    store = chosen_store()
    bad = plan_answer(
        related_work=[
            claim("An LSTM reached 54.3% accuracy.", "literature_fact", "E01-1"),
            claim("A paper we never read says otherwise.", "literature_fact", "E09-9"),
            claim("Most studies use one split.", "literature_fact", "E03-1"),
            claim("Our ablation differs.", "proposal"),
        ]
    )
    fake = answers(plan=bad)  # the same answer both times: the re-ask does not fix it
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert prompts_sent(fake) == ["plan", "plan"]
    retry = fake.requests[1].messages
    assert [role for role, _ in retry] == ["user", "assistant", "user"]
    assert "E09-9" in retry[2][1] and "not in the evidence table" in retry[2][1]
    texts = [c.text for c in result.plan.sections["related_work"].claims]
    assert "A paper we never read says otherwise." not in texts and len(texts) == 3
    assert result.report["dropped_claims"][0]["problems"][0].startswith("cites E09-9")
    logged = [f for f in failures() if f["stage"] == "plan"]
    assert (
        len(logged) == 1 and logged[0]["type"] == "claim_unsupported" and logged[0]["detected_by"] == "guard"
    )


def test_experiments_may_only_hold_planned_claims_and_a_fixed_reply_is_used():
    store = chosen_store()
    wrong = plan_answer(
        experiments=[
            claim("Prior work used accuracy.", "literature_fact", "E01-1"),
            claim("We will compare feature sets.", "planned_experiment"),
            claim("A random walk is the baseline.", "planned_experiment"),
            claim("Sentiment will not help.", "hypothesis"),
        ]
    )
    fake = answers()
    fake.set_output("plan", wrong, plan_answer())
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert (
        "experiments section may only hold planned_experiment and hypothesis"
        in fake.requests[1].messages[2][1]
    )
    assert {c.kind for c in result.plan.sections["experiments"].claims} <= {
        "planned_experiment",
        "hypothesis",
    }
    assert result.report["dropped_claims"] == [] and len(result.report["attempts"]) == 2


def test_observed_system_result_without_user_results_is_dropped():
    store = chosen_store()
    fabricated = plan_answer(
        conclusion=[
            claim("Our ablation reached 61% accuracy.", "observed_system_result"),
            claim("The ablation isolates each source.", "proposal"),
            claim("The result will tell which data to collect.", "proposal"),
            claim("Negative results are informative.", "hypothesis"),
            claim("Code will be public.", "proposal"),
        ]
    )
    result = run_plan(store, make_gateway(answers(plan=fabricated)), PLAN_OPTIONS)
    assert all(c.kind != "observed_system_result" for c in result.plan.all_claims())
    assert [f["type"] for f in failures()] == ["status_upgrade"]


def test_a_plan_without_a_section_is_rejected_by_the_schema():
    """D-097: every body section is a required field, so a reply without one fails the schema (asked again
    once by the gateway, then the stage fails); it never reaches the plan checks."""
    store = chosen_store()
    missing = plan_answer()
    del missing["sections"]["sec3_methodology"]
    fake = answers(plan=missing)
    with pytest.raises(llm.LLMSchemaError, match="PlanDraft schema twice"):
        run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert prompts_sent(fake) == ["plan", "plan"]
    assert "sec3_methodology" in fake.requests[1].messages[2][1]  # the schema re-ask names the missing field
    assert store.read_manifest().stage_status["plan"].status == "failed"


def test_a_reply_that_repeats_a_section_is_re_asked_and_never_merged_or_dropped():
    """Regression for run 20261204-025414-dev-01-b542, whose plan replies gave related_work twice. The section
    object cannot hold a key twice; if a reply's JSON repeats one anyway, the parse fails instead of keeping
    the last value, the gateway asks again with the error, and the plan comes only from the clean reply."""
    store = chosen_store()
    good = plan_answer()
    field_name = PLAN_SECTION_FIELDS["related_work"]
    extra = {"goal": "Set up the closest prior work.", "claims": [claim("Our ablation differs.", "proposal")]}
    first = json.dumps(good["sections"][field_name])
    repeated = json.dumps(good).replace(
        f'"{field_name}": {first}', f'"{field_name}": {first}, "{field_name}": {json.dumps(extra)}', 1
    )
    assert repeated.count(f'"{field_name}"') == 2
    fake = answers(plan=good).reply_on_call(1, repeated)
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert prompts_sent(fake) == ["plan", "plan"]
    retry = fake.requests[1].messages[2][1]
    assert f"the reply gives the key '{field_name}' twice in one JSON object" in retry
    assert [c.text for c in result.plan.sections["related_work"].claims] == [
        item["text"] for item in good["sections"][field_name]["claims"]
    ]
    assert [line.status for line in store.read_jsonl(CALLS_FILE, CallRecord)] == ["schema_invalid", "ok"]


def test_a_related_work_longer_than_the_claim_range_is_a_warning_not_a_failure():
    """The b542 replies needed 12 related-work claims (general positioning plus one literature_fact and one
    proposal claim per closest prior paper) and split the section to stay within 4 to 8. With one field per
    section they land in one section: the claim count is a soft rule, re-asked once and then reported."""
    store = chosen_store()
    long_related = [
        claim("An LSTM reached 54.3% accuracy.", "literature_fact", "E01-1"),
        claim("Weekly horizons showed no gain over a random walk.", "literature_fact", "E01-2"),
        claim("Sentiment features improved accuracy by 3.2 points.", "literature_fact", "E02-1"),
        claim("Most studies evaluate on one chronological split.", "literature_fact", "E03-1"),
        claim("These studies vary the data and the model together.", "proposal"),
        claim("Our ablation holds the model fixed.", "proposal"),
        claim("The LSTM study forecasts daily direction.", "literature_fact", "E01-1"),
        claim("Our ablation differs from the LSTM study by comparing sources.", "proposal"),
        claim("The survey finds single-split evaluation is common.", "literature_fact", "E03-1"),
        claim("Our ablation differs from the survey by testing every source the same way.", "proposal"),
        claim("Sentiment is one of the sources we compare.", "proposal"),
        claim("We report every source under one protocol.", "proposal"),
    ]
    fake = answers(plan=plan_answer(related_work=long_related))
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert prompts_sent(fake) == ["plan", "plan"]  # the soft rule is re-asked once
    assert "section related_work has 12 claims; give 4 to 8" in fake.requests[1].messages[2][1]
    assert len(result.plan.sections["related_work"].claims) == 12
    assert "section related_work has 12 claims; give 4 to 8" in result.report["warnings"]
    assert store.read_manifest().stage_status["plan"].status == "done"


def test_an_archived_run_is_never_replanned_after_the_plan_prompt_changed():
    """The plan prompt is part of the plan stage's input hash. Step 09C (A3, A4) changed ``plan.md``, so a run
    archived with the older prompt (here an example run) can no longer reuse its plan stage; because its v0 is
    frozen, the stage refuses to run again instead of planning anew under a frozen draft: no model call. The
    archived plan itself stays readable (replay and the revision chains only read it).

    Until step 09C this test asserted that the same example run reused its plan after D-097. That still holds
    for what D-097 changed (the reply schema is not part of the input hash); it can no longer be shown with a
    run made under ``plan@v2``."""
    run_id = "20261203-235357-dev-01-b9fe"
    shutil.copytree(
        config.REPO_ROOT / "tests" / "fixtures" / "example_runs" / run_id, config.runs_dir() / run_id
    )
    store = RunStore.open(run_id)
    assert store.read_json(PLAN_REPORT_FILE)["prompt"] != llm.load_prompt("plan").ref
    fake = FakeLLM({})  # no answers: any call would fail the test
    with pytest.raises(run_data.V0FrozenError, match="frozen"):
        run_plan(store, make_gateway(fake))
    assert fake.calls == 0
    assert set(read_plan(store).sections) == set(BODY_SECTION_NAMES)


def test_closest_prior_work_missing_from_related_work_is_re_asked_and_then_a_warning():
    store = chosen_store()
    no_s03 = plan_answer(
        related_work=[
            claim("An LSTM reached 54.3% accuracy.", "literature_fact", "E01-1"),
            claim("Weekly horizons showed no gain.", "literature_fact", "E01-2"),
            claim("Sentiment improved accuracy.", "literature_fact", "E02-1"),
            claim("Our ablation differs.", "proposal"),
        ]
    )
    fake = answers(plan=no_s03)
    result = run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    assert "related_work cites no evidence of S03" in fake.requests[1].messages[2][1]
    assert any("S03" in warning for warning in result.report["warnings"])


# =========================================================================== draft
def planned_store(**overrides: Any) -> tuple[RunStore, FakeLLM]:
    store = chosen_store()
    fake = answers(**overrides)
    run_plan(store, make_gateway(fake), PLAN_OPTIONS)
    return store, fake


def test_sections_get_only_their_evidence_after_a_shared_prefix_and_the_abstract_comes_last():
    store, fake = planned_store()
    result = run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    section_requests = [r for r in fake.requests if r.prompt_id == "section_write"]
    assert len(section_requests) == 5
    prompts = {section_of(r): r.messages[0][1] for r in section_requests}
    prefixes = {text.split("Section to write:")[0] for text in prompts.values()}
    assert len(prefixes) == 1  # byte-identical shared part, so OpenAI can serve it from the prompt cache
    shared = prefixes.pop()
    assert "Fixed terminology (use these exact names): method: feature-set ablation" in shared
    assert "related_work_exists, score 3/5; closest prior work: S01 'Paper 1 on Bitcoin direction'" in shared
    related = prompts["Related Work"].split("Section to write:")[1]
    assert "E01-1 | S01" in related and "E03-1 | S03" in related and "E02-1" not in related
    assert "Group prior work by approach" in related
    method = prompts["Methodology"].split("Section to write:")[1]
    assert "(none: this section cites no prior work" in method and "Describe the data" in method
    assert fake.requests[-1].prompt_id == "abstract_write"
    assert "## Related Work" in fake.requests[-1].messages[0][1]
    version = result.version
    assert [s.name for s in version.sections] == [
        "abstract",
        "introduction",
        "related_work",
        "methodology",
        "experiments",
        "conclusion",
    ]
    assert [b.id for b in version.section("introduction").blocks] == ["introduction-p1", "introduction-p2"]
    assert version.version_id == "draft" and version.strategy == "draft" and not version.accepted
    assert store.read_json(DRAFT_FILE, DraftVersion) == version
    assert store.read_text("draft.md").startswith("## Abstract\n\n")
    report = store.read_json(DRAFT_REPORT_FILE)
    assert report["sections"]["related_work"]["evidence_ids"] == ["E01-1", "E01-2", "E03-1"]
    assert not any(item["rewritten"] for item in report["sections"].values())


def test_at_most_three_sections_are_written_at_the_same_time():
    lock = threading.Lock()
    state = {"now": 0, "most": 0}
    write = section_writer()

    def slow(request: llm.BackendRequest) -> str:
        with lock:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return write(request)

    store, fake = planned_store(section_write=slow)
    run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    assert 1 < state["most"] <= 3


def test_a_section_far_outside_its_budget_is_rewritten_once():
    long_text = " ".join(["Each model will use the same protocol."] * 20)  # 140 words for a 20-60 budget
    calls = {"n": 0}

    def methodology_first_long(request: llm.BackendRequest) -> str:
        if section_of(request) == "Methodology" and len(request.messages) == 1:
            calls["n"] += 1
            return long_text
        return SECTION_TEXTS[section_of(request)]

    store, fake = planned_store(section_write=methodology_first_long)
    result = run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    retries = [r for r in fake.requests if r.prompt_id == "section_write" and len(r.messages) == 3]
    assert len(retries) == 1 and calls["n"] == 1
    assert retries[0].messages[1] == ("assistant", long_text)
    assert "the text has 140 words; write 20 to 60 words" in retries[0].messages[2][1]
    item = result.report["sections"]["methodology"]
    assert item["rewritten"] and item["words"] < 60 and item["warnings"] == []


def test_bullet_lists_are_rewritten_once_and_never_stripped():
    bullets = "We will:\n- train one model per feature set\n- compare them with a random walk"

    def experiments_bullets(request: llm.BackendRequest) -> str:
        if section_of(request) == "Experiments" and len(request.messages) == 1:
            return bullets
        return SECTION_TEXTS[section_of(request)]

    store, fake = planned_store(section_write=experiments_bullets)
    result = run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    assert result.version.section("experiments").text == SECTION_TEXTS["Experiments"]
    assert "bullet or numbered list" in result.report["sections"]["experiments"]["attempts"][0]["problems"][0]


def test_bullets_left_after_the_rewrite_fail_the_stage():
    bullets = "We will:\n- train one model per feature set\n- compare them with a random walk"
    store, fake = planned_store(
        section_write=lambda r: bullets if section_of(r) == "Experiments" else SECTION_TEXTS[section_of(r)]
    )
    with pytest.raises(DraftError, match="still breaks the format"):
        run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    assert not store.exists(DRAFT_FILE)
    assert store.read_manifest().stage_status["draft"].status == "failed"


def test_format_problems_find_headings_and_title_lines():
    assert format_problems("## Methodology\n\nText.")
    assert format_problems("**Data**\nText.")
    assert format_problems("Methodology\n\nWe will train models.")
    assert format_problems("1. First step.\n2. Second step.")
    assert format_problems("One paragraph.\n\nAnother.", one_paragraph=True)
    assert format_problems("We will compare 3 models - a random walk among them.") == []


def test_citations_outside_the_section_evidence_and_result_claims_are_re_asked():
    texts = {
        "Methodology": "We will train one model per feature set [@S02]. Each model uses the same "
        "walk-forward protocol and the same tuning budget.",
        "Experiments": "Our results show that sentiment adds nothing beyond technical indicators on daily "
        "data for every horizon we tested.",
    }
    store, fake = planned_store(section_write=section_writer(texts))
    result = run_draft(store, make_gateway(fake), DRAFT_OPTIONS)  # the same answers again: warnings remain
    method = result.report["sections"]["methodology"]
    assert method["rewritten"] and "the text cites S02" in method["warnings"][0]
    experiments = result.report["sections"]["experiments"]
    assert "states results of our own work" in experiments["warnings"][0]


# =========================================================================== verify and v0
def test_a_clean_draft_becomes_v0_unchanged():
    store = chosen_store()
    fake = answers()
    result = to_v0(store, fake)
    v0 = result.v0
    draft = store.read_json(DRAFT_FILE, DraftVersion)
    assert v0.version_id == "v0" and v0.strategy == "draft" and v0.accepted and v0.parent_id is None
    assert v0.text_sha256 == draft.text_sha256
    assert "repair" not in prompts_sent(fake)
    summary = result.report["summary"]
    assert summary["cited_sentences_draft"] == 5 and summary["verdicts_draft"]["supported"] == 5
    assert (summary["repaired"], summary["deleted"]) == (0, 0)
    markdown = store.read_text("versions/v0.md")
    assert re.findall(r"^## (.+)$", markdown, flags=re.M) == [
        "Abstract",
        "Introduction",
        "Related Work",
        "Methodology",
        "Experiments",
        "Conclusion",
    ]
    audit = store.read_json(SUPPORT_AUDIT_FILE)
    assert audit["summary"]["v0_cited_sentences"] == 5 and audit["batch_size"] == 8
    assert all(entry["audit"]["prompt_id"] == "support_audit@v1" for entry in audit["v0_sentences"])


def test_a_sentence_still_unsupported_after_the_repair_is_deleted_and_recorded():
    texts = {
        "Related Work": SECTION_TEXTS["Related Work"].replace(
            "Most studies evaluate", "Sentiment doubled profits WRONG [@S02]. Most studies evaluate"
        )
    }
    store = chosen_store()
    fake = answers(
        section_write=section_writer(texts),
        repair=repairer({"WRONG": "Sentiment still WRONG on profits [@S02]."}),
    )
    result = to_v0(store, fake)
    v0 = result.v0
    assert "WRONG" not in v0.markdown and v0.strategy == "repair"
    report = store.read_json(VERIFY_REPORT_FILE)
    item = report["repair"]["items"][0]
    assert item["outcome"] == "deleted" and item["audit_verdict"] == "unsupported"
    assert item["rewrite"] == "Sentiment still WRONG on profits [@S02]."
    assert item["reaudit"][0]["verdict"] == "unsupported"
    assert "after the repair the support audit judged it unsupported" in item["reason"]
    assert report["summary"]["deleted"] == 1 and report["summary"]["repaired"] == 0
    logged = [f for f in failures() if f["stage"] == "verify"]
    assert (
        len(logged) == 1 and logged[0]["type"] == "claim_unsupported" and logged[0]["detected_by"] == "audit"
    )
    assert (
        "deleted from v0" in logged[0]["summary"]
        and "Sentiment doubled profits WRONG" in logged[0]["summary"]
    )
    assert any("Deleted related_work-p1-s3" in e.message for e in store.read_events())
    draft = store.read_json(DRAFT_FILE, DraftVersion)
    assert "WRONG" in draft.markdown  # the text before verification is kept as it was


def test_a_repaired_sentence_replaces_only_itself():
    texts = {
        "Related Work": SECTION_TEXTS["Related Work"].replace(
            "Weekly horizons showed no gain over a random walk [@S01].",
            "Sentiment improved directional accuracy by 4.1 points [@S02].",
        )
    }
    store = chosen_store()
    fake = answers(
        section_write=section_writer(texts),
        repair=repairer({"4.1": "Sentiment features improved directional accuracy by 3.2 points [@S02]."}),
    )
    result = to_v0(store, fake)
    draft = store.read_json(DRAFT_FILE, DraftVersion)
    before = split_sentences(draft.section("related_work").blocks[0].text)
    after = split_sentences(result.v0.section("related_work").blocks[0].text)
    assert before[1] == "Sentiment improved directional accuracy by 4.1 points [@S02]."
    assert after[1] == "Sentiment features improved directional accuracy by 3.2 points [@S02]."
    assert before[0] == after[0] and before[2] == after[2]  # every other sentence word for word
    assert result.v0.section("introduction") == draft.section("introduction")
    item = result.report["repair"]["items"][0]
    assert item["outcome"] == "repaired" and item["error_codes"] == ["number_not_in_evidence"]
    repair_prompt = next(r for r in fake.requests if r.prompt_id == "repair").messages[0][1]
    assert "the number(s) 4.1 appear in no evidence quote" in repair_prompt
    assert 'E02-1 quote: "Sentiment features from 2,500 tweets' in repair_prompt
    audit = store.read_json(SUPPORT_AUDIT_FILE)
    repaired = [e for e in audit["v0_sentences"] if e["origin"] == "repair"]
    assert len(repaired) == 1 and repaired[0]["audit"]["target"] == "repair/related_work-p1-s2"


def test_a_result_claim_in_experiments_is_repaired_or_deleted():
    texts = {
        "Experiments": "We plan to compare directional accuracy across feature sets against a random walk. "
        "Our results show that sentiment adds nothing beyond technical indicators."
    }
    store = chosen_store()
    fake = answers(
        section_write=section_writer(texts),
        repair=repairer(
            {"Our results show": "We expect that sentiment adds nothing beyond technical indicators."}
        ),
    )
    result = to_v0(store, fake)
    assert result.report["summary"]["errors_draft"] == {"result_claim": 1}
    assert "We expect that sentiment adds nothing" in result.v0.section("experiments").text
    assert result.report["summary"]["errors_v0"] == {}


def test_a_rewrite_that_drops_its_citation_is_deleted_not_kept_uncited():
    texts = {
        "Related Work": SECTION_TEXTS["Related Work"].replace(
            "Most studies evaluate", "Sentiment helps OPPOSITE [@S02]. Most studies evaluate"
        )
    }
    store = chosen_store()
    fake = answers(
        section_write=section_writer(texts), repair=repairer({"OPPOSITE": "Sentiment may help some models."})
    )
    result = to_v0(store, fake)
    item = result.report["repair"]["items"][0]
    assert item["audit_verdict"] == "contradicted" and item["outcome"] == "deleted"
    assert "has no citation marker" in item["reason"]
    assert "Sentiment may help some models." not in result.v0.markdown


def test_partial_sentences_stay_and_are_flagged_for_spot_checks():
    texts = {
        "Introduction": SECTION_TEXTS["Introduction"].replace(
            "Sentiment features improved", "Sentiment features NARROW improved"
        )
    }
    store = chosen_store()
    result = to_v0(store, answers(section_write=section_writer(texts)))
    assert "NARROW" in result.v0.markdown
    flagged = [e for e in result.audit["v0_sentences"] if e["spot_check"]]
    assert [e["sentence_id"] for e in flagged] == ["introduction-p1-s3"]
    assert result.report["summary"]["partial_flagged"] == 1


def test_audit_items_carry_every_evidence_item_of_the_cited_sources_only():
    store = chosen_store()
    fake = answers()
    to_v0(store, fake)
    audit_prompts = [r.messages[0][1] for r in fake.requests if r.prompt_id == "support_audit"]
    assert len(audit_prompts) == 1  # 5 cited sentences fit one batch of 8
    item = audit_prompts[0].split("Item 1\n")[1].split("Item 2\n")[0]
    assert item.startswith("Sentence: An LSTM reached an accuracy of 54.3%")
    assert 'E01-1 quote: "reach an accuracy' in item and "E01-2 quote" in item and "E02-1" not in item


def test_batches_hold_at_most_eight_sentences():
    cases = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
    many = " ".join(
        f"An LSTM reached an accuracy of 54.3% on 1,000 test days in case {c} [@S01]." for c in cases
    )
    store = chosen_store()
    fake = answers(section_write=section_writer({"Related Work": many}))
    store_plan = PlanOptions(word_budgets={**BUDGETS, "related_work": (100, 200)})
    gateway = make_gateway(fake)
    run_plan(store, gateway, store_plan)
    run_draft(store, gateway, DRAFT_OPTIONS)
    result = run_verify(store, gateway, VerifyOptions(batch_size=8))
    sizes = [len(items_of(r)) for r in fake.requests if r.prompt_id == "support_audit"]
    assert sorted(sizes) == [4, 8] and result.report["summary"]["cited_sentences_draft"] == 12


def test_v0_is_written_once_and_never_changed_afterwards():
    store = chosen_store()
    fake = answers()
    result = to_v0(store, fake)
    with pytest.raises(ArtifactExistsError, match="immutable"):
        store.write_version(result.v0)
    with pytest.raises(ArtifactExistsError):
        store.write_text("versions/v0.md", "changed")
    calls = len(fake.requests)
    again = run_verify(store, make_gateway(fake))
    assert again.reused and len(fake.requests) == calls
    # Other inputs (here: a different plan option) would make another plan: refused, nothing is rewritten.
    plan_before = store.read_text(PLAN_FILE)
    with pytest.raises(run_data.V0FrozenError, match="frozen"):
        run_plan(store, make_gateway(fake), PlanOptions(word_budgets={**BUDGETS, "conclusion": (10, 30)}))
    assert store.read_text(PLAN_FILE) == plan_before
    with pytest.raises(run_data.V0FrozenError):
        run_verify(store, make_gateway(fake), VerifyOptions(batch_size=4))
    assert run_data.read_v0(store) == result.v0


def test_novelty_claims_are_errors_when_the_idea_was_judged_already_done():
    texts = {
        "Conclusion": "This is the first study of its kind for Bitcoin data. It isolates the contribution of "
        "every public data source under one protocol."
    }
    store = chosen_store(forbidden=True)
    fake = answers(
        section_write=section_writer(texts),
        repair=repairer({"first study": "This study re-examines the evidence for every public data source."}),
    )
    gateway = make_gateway(fake)
    run_plan(store, gateway, PLAN_OPTIONS)
    assert 'novelty_claim_forbidden": true' in fake.requests[0].messages[0][1]
    draft = run_draft(store, gateway, DRAFT_OPTIONS)
    assert any("claims novelty" in w for w in draft.report["sections"]["conclusion"]["warnings"])
    assert "Warning: The paper must not claim novelty" in fake.requests[1].messages[0][1]
    result = run_verify(store, gateway)
    assert result.report["summary"]["errors_draft"] == {"novelty_claim": 1}
    assert "re-examines" in result.v0.section("conclusion").text


# =========================================================================== the command
def test_draft_command_runs_to_v0_and_then_only_reports_it():
    store = chosen_store()
    fake = answers()
    out, err = io.StringIO(), io.StringIO()
    code = run_draft_command(
        store.run_id,
        out=out,
        err=err,
        gateway=make_gateway(fake),
        plan_options=PLAN_OPTIONS,
        draft_options=DRAFT_OPTIONS,
    )
    text = out.getvalue()
    assert code == 0, err.getvalue()
    assert f"Plan ({llm.load_prompt('plan').ref}" in text and "generated now" in text
    assert "Audit verdicts (draft): supported 5, partial 0, unsupported 0, contradicted 0" in text
    assert "Repair round: 0 problem sentence(s): 0 repaired, 0 deleted" in text
    assert "v0 (frozen, strategy draft)" in text and "versions" in text
    assert re.search(r"^  related_work +\d+  20-60 +within$", text, flags=re.M)
    assert "Cost of this command: $" in text and "Time:" in text
    assert store.read_manifest().status == "interrupted"
    calls = len(store.read_jsonl(CALLS_FILE, CallRecord))
    out2 = io.StringIO()
    assert run_draft_command(store.run_id, out=out2, err=err, gateway=make_gateway(fake)) == 0
    assert "v0 is frozen: reporting the archived" in out2.getvalue()
    assert "Cost of this command: $0.000000 (0 model call(s)" in out2.getvalue()
    assert len(store.read_jsonl(CALLS_FILE, CallRecord)) == calls


def test_draft_command_needs_a_chosen_idea(capsys):
    store = start_run(BRIEF, mode="full")
    assert run_draft_command(store.run_id) == 2
    assert "no idea.json" in capsys.readouterr().err
    assert run_draft_command("20991231-000000-nope-0000") == 2


def test_draft_is_a_real_command_now(capsys):
    assert cli.main(["draft", "--run-id", "20991231-000000-nope-0000"]) == 2
    assert "not implemented" not in capsys.readouterr().err


def test_plan_json_holds_the_contract_on_disk():
    store = chosen_store()
    run_plan(store, make_gateway(answers()), PLAN_OPTIONS)
    data = store.read_json(PLAN_FILE)
    assert PaperPlan.model_validate(data).sections["introduction"].claims[0].support_status == "unverified"
    report = store.read_json(PLAN_REPORT_FILE)
    assert report["claim_kinds"]["literature_fact"] >= 3 and report["totals"]["model_calls"] == 1


def test_answered_ids_are_normalised_but_never_invented():
    from papertrail.nodes.verify import answered_problems, normalize_item_id

    assert [normalize_item_id(x) for x in ("3", "Item 3", "#3", "3.", " 3 ", "p2", "item P2")] == [
        "3",
        "3",
        "3",
        "3",
        "3",
        "P2",
        "P2",
    ]
    assert answered_problems(["1", "1", "4"], ["1", "2"], "items") == [
        "items answered more than once: 1; answer each exactly once",
        "answers for items that were not asked: 4",
        "items without an answer: 2; answer every one of them",
    ]


def test_evidence_ids_as_markers_are_re_asked_at_draft_time():
    """DEV-01 attempt 1: the Experiments writer cited evidence ids ([@E06-2]); nothing noticed it before
    verify."""
    bad = (
        "We plan to compare directional accuracy across feature sets against a random walk [@E01-1]. The "
        "hypothesis is supported if sentiment adds no gain beyond technical indicators."
    )

    def experiments_first_bad(request: llm.BackendRequest) -> str:
        if section_of(request) == "Experiments" and len(request.messages) == 1:
            return bad
        return SECTION_TEXTS[section_of(request)]

    store, fake = planned_store(section_write=experiments_first_bad)
    result = run_draft(store, make_gateway(fake), DRAFT_OPTIONS)
    item = result.report["sections"]["experiments"]
    assert item["rewritten"] and "names evidence id(s) E01-1" in " ".join(item["attempts"][0]["problems"])
    assert result.version.section("experiments").text == SECTION_TEXTS["Experiments"]


def test_a_marker_with_evidence_ids_is_repaired_with_the_source_key():
    texts = {
        "Related Work": SECTION_TEXTS["Related Work"].replace(
            "Most studies evaluate on a single chronological split [@S03].",
            "Most studies evaluate on a single chronological split [@E03-1].",
        )
    }
    store = chosen_store()
    fake = answers(
        section_write=section_writer(texts),
        repair=repairer({"[@E03-1]": "Most studies evaluate on a single chronological split [@S03]."}),
    )
    # The draft stage asks for a rewrite once; the canned writer repeats itself, so verify sees the marker.
    result = to_v0(store, fake)
    repair_prompt = next(r for r in fake.requests if r.prompt_id == "repair").messages[0][1]
    assert "here [@S03]" in repair_prompt and 'E03-1 quote: "most studies evaluate' in repair_prompt
    item = result.report["repair"]["items"][0]
    assert item["error_codes"] == ["malformed_marker"] and item["outcome"] == "repaired"
    assert "Most studies evaluate on a single chronological split [@S03]." in result.v0.markdown


def test_verify_resumes_after_a_crash_between_writing_v0_and_marking_the_stage_done():
    store = chosen_store()
    fake = answers()
    result = to_v0(store, fake)
    v0_bytes = store.path("versions", "v0.json").read_bytes()
    h = store.read_manifest().stage_status["verify"].input_hash
    store.stage_started("verify", input_hash=h)  # as if the process died before stage_done
    calls = len(fake.requests)
    again = run_verify(store, make_gateway(fake))
    assert not again.reused and again.v0 == result.v0
    assert store.path("versions", "v0.json").read_bytes() == v0_bytes  # not rewritten
    assert store.read_manifest().stage_status["verify"].status == "done"
    assert len(fake.requests) == calls  # every call came from the disk cache
