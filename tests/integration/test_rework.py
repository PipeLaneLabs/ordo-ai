"""Rejected and cut-off work, through the real graph and agents."""

from pathlib import Path

import pytest

from src.config import settings
from src.demo import USER_REQUEST, ScriptedLLM
from src.llm.base_client import LLMResponse
from src.orchestration.factory import build_controller
from src.orchestration.state import WorkflowState

REQUIREMENTS, CHECK = "# Requirements Analysis Task", "# Requirements Validation Task"
ISSUE = "Choose what happens to non-English letters"
REJECTED = (
    "**Status:** REJECTED\n**Decision:** REJECTED\n**Blocking Issues:** 1\n\n"
    f"### Must-Fix (Blocking Issues)\n1. {ISSUE}\n"
)
APPROVED = (
    "**Status:** APPROVED\n**Decision:** APPROVED\n**Blocking Issues:** 0\n\n"
    "### Must-Fix (Blocking Issues)\n1. **None.** The rest is ready.\n"
)
ROUTE = (
    '{"root_cause": "An open choice", "target_agent": "RequirementsStrategy", '
    '"reasoning": "r", "circular_routing_detected": false, '
    '"escalate_to_human": false, "recommended_action": "a"}'
)


class Model(ScriptedLLM):
    """The demo's script, with other replies for some agents; keeps every prompt."""

    def __init__(self, replies: dict[str, list[tuple[str, str]]]) -> None:
        super().__init__()
        self.replies = replies
        self.prompts: list[str] = []
        self.limits: list[int] = []

    async def generate(
        self, prompt: str, max_tokens: int = 2000, *args: object, **kwargs: object
    ) -> LLMResponse:
        self.prompts.append(prompt)
        self.limits.append(max_tokens)
        response = await super().generate(prompt, max_tokens)
        for marker, queue in self.replies.items():
            if prompt.startswith(marker) and queue:
                content, finish_reason = queue.pop(0)
                return response.model_copy(
                    update={"content": content, "finish_reason": finish_reason}
                )
        return response

    def sent_to(self, marker: str) -> list[str]:
        return [prompt for prompt in self.prompts if prompt.startswith(marker)]


async def run(model: Model, tmp_path: Path) -> WorkflowState:
    quiet = settings.model_copy(
        update={
            "workspace_dir": str(tmp_path),
            "human_approval_tier_4": False,
            "human_approval_final": False,
        }
    )
    controller = build_controller(quiet, "rework", llm_client=model)
    return await controller.execute_workflow(USER_REQUEST, "rework")


@pytest.mark.asyncio
async def test_rejected_requirements_are_redone_with_the_reasons(
    tmp_path: Path,
) -> None:
    model = Model(
        {
            CHECK: [(REJECTED, "stop"), (APPROVED, "stop")],
            "# ROOT CAUSE ANALYSIS": [(ROUTE, "stop")],
        }
    )

    state = await run(model, tmp_path)

    first, second = model.sent_to(REQUIREMENTS)
    assert ISSUE not in first
    assert ISSUE in second
    assert "FR-001" in second, "the agent gets its previous version"
    assert ISSUE not in model.sent_to("# System Architecture Design Task")[0]
    assert state["current_phase"] == "completed"


@pytest.mark.asyncio
async def test_a_cut_off_reply_is_asked_for_again_with_more_room(
    tmp_path: Path,
) -> None:
    model = Model({CHECK: [(REJECTED, "length"), (APPROVED, "stop")]})

    state = await run(model, tmp_path)

    checks = [
        limit
        for prompt, limit in zip(model.prompts, model.limits, strict=True)
        if prompt.startswith(CHECK)
    ]
    assert checks == [6000, 12000]
    assert state["current_phase"] == "completed"


@pytest.mark.asyncio
async def test_a_reply_cut_off_twice_is_rejected_even_if_it_approves(
    tmp_path: Path,
) -> None:
    model = Model({CHECK: [(APPROVED, "length")] * 20})

    state = await run(model, tmp_path)

    assert state["current_phase"] == "failed"
    assert "tier_1_validator" not in state["quality_gates_passed"]


@pytest.mark.asyncio
async def test_a_rejection_cannot_be_routed_past_its_gate(tmp_path: Path) -> None:
    # The demo's script always sends rejected work to the engineer, a later stage.
    model = Model({CHECK: [(REJECTED, "stop"), (APPROVED, "stop")]})

    state = await run(model, tmp_path)

    assert len(model.sent_to(CHECK)) == 2
    assert len(model.sent_to("# System Architecture Design Task")) == 1
    assert "tier_1_validator" in state["quality_gates_passed"]


@pytest.mark.asyncio
async def test_every_agent_knows_the_language(tmp_path: Path) -> None:
    model = Model({})

    await run(model, tmp_path)

    assert all("The product is Python 3.12 code" in p for p in model.prompts)


@pytest.mark.asyncio
async def test_layout_is_fixed_without_the_model(tmp_path: Path) -> None:
    # The first real Gemini run ended over a line one character too long.
    untidy = (
        "from typing import Final\nimport re\n\n"
        'WORDS: Final = re.compile(r"[a-z0-9]+", re.IGNORECASE | re.ASCII | re.VERBOSE'
        " | re.DOTALL)\n\n"
        "def slugify(title: str) -> str:\n"
        '    """Return the title as a slug."""\n'
        "    words = WORDS.findall(title.lower())\n"
        "    if not words:\n"
        '        raise ValueError("title has no letters or digits")\n'
        "    return '-'.join(words)\n"
    )
    reply = f"```python:src/__init__.py\n```\n\n```python:src/slug.py\n{untidy}```\n"
    model = Model({"You are the Software Engineer Agent": [(reply, "stop")]})

    state = await run(model, tmp_path)

    assert state["rejection_count"] == 0
    code = state["code_files"]["src/slug.py"]
    assert code.startswith("import re\nfrom typing import Final\n")
    assert max(map(len, code.splitlines())) <= 88
    assert (tmp_path / "rework" / "src" / "slug.py").read_text() == code


@pytest.mark.asyncio
async def test_two_test_files_may_have_the_same_name(tmp_path: Path) -> None:
    test = (
        "from src.slug import slugify\n\n\n"
        "def test_slugify() -> None:\n"
        '    assert slugify("A b") == "a-b"\n'
    )
    both = "".join(
        f"```python:tests/{folder}test_slug.py\n{test}```\n\n"
        for folder in ("", "unit/")
    )
    model = Model({"You are the Quality Engineer Agent": [(both, "stop")]})

    state = await run(model, tmp_path)

    assert set(state["test_files"]) == {"tests/test_slug.py", "tests/unit/test_slug.py"}
    assert state["current_phase"] == "completed"


@pytest.mark.asyncio
async def test_failing_tests_are_explained_to_the_agent_that_fixes_them(
    tmp_path: Path,
) -> None:
    quality = "You are the Quality Engineer Agent"
    wrong = (
        "from src.slug import slugify\n\n\n"
        "def test_slugify() -> None:\n"
        '    assert slugify("A b") == "a_b"\n'
    )
    model = Model(
        {
            quality: [(f"```python:tests/test_slug.py\n{wrong}```\n", "stop")],
            "# ROOT CAUSE ANALYSIS": [
                (ROUTE.replace("RequirementsStrategy", "SoftwareEngineer"), "stop"),
                (ROUTE.replace("RequirementsStrategy", "QualityEngineer"), "stop"),
            ],
        }
    )

    state = await run(model, tmp_path)

    causes = model.sent_to("# ROOT CAUSE ANALYSIS")
    assert "assert 'a-b' == 'a_b'" in causes[1]
    assert "assert 'a-b' == 'a_b'" in model.sent_to(quality)[1]
    assert state["current_phase"] == "completed"
    assert state["stage_rejections"] == {
        "tier_3_static_analysis": 1,
        "tier_3_quality": 1,
    }


@pytest.mark.asyncio
async def test_modules_that_import_each_other_pass_the_type_check(
    tmp_path: Path,
) -> None:
    # The model of the first splitter run wrote no src/__init__.py.
    reply = (
        '```python:src/slug.py\n"""Slugs."""\n\n\ndef slugify(title: str) -> str:\n'
        '    """Return the slug."""\n    words = title.lower().replace("!", "")\n'
        '    if not words:\n        raise ValueError("title has no letters or digits")\n'
        '    return "-".join(words.replace(",", "").split())\n```\n\n'
        '```python:src/shout.py\n"""Loud slugs."""\n\nfrom src.slug import slugify\n\n\n'
        'def shout(title: str) -> str:\n    """Return a loud slug."""\n'
        "    return slugify(title).upper()\n```\n"
    )
    model = Model({"You are the Software Engineer Agent": [(reply, "stop")]})

    state = await run(model, tmp_path)

    assert "tier_3_static_analysis" in state["quality_gates_passed"]
    assert "tier_3_static_analysis" not in state["stage_rejections"]
