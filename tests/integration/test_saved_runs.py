"""Runs survive a restart: the real graph, the real file, and a new service."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from src.api.schemas import EventKind, RunResponse, WorkflowStatus
from src.api.workflow_service import NotAwaitingApprovalError, WorkflowService
from src.exceptions import ConfigurationError
from src.observability.trace import LogKind
from src.orchestration.controller import OrchestrationController
from src.orchestration.nodes import DEVIATION_NODE, PIPELINE
from src.storage.run_store import RunStore
from tests.mocks.scripted_agents import PASSING, make_controller, make_settings
from tests.mocks.scripted_agents import route_to as route

ALL = [stage.node for stage in PIPELINE]


class Server:
    """Starts services one after the other on the same file, as restarts do."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.agents: dict[str, Any] = {}
        self.service = self.start()

    def start(self, **results: Any) -> WorkflowService:
        settings = make_settings(workspace_dir=str(self.root / "work"))

        def build(run_id: str) -> OrchestrationController:
            (self.root / "work" / run_id).mkdir(parents=True, exist_ok=True)
            controller, self.agents = make_controller(settings, results)
            return controller

        self.service = WorkflowService(settings, build)
        self.service.open(RunStore(self.root / "runs.db"))
        return self.service

    async def restart(self, **results: Any) -> WorkflowService:
        await self.service.shutdown()
        return self.start(**results)

    async def crash(self, **results: Any) -> WorkflowService:
        """Stop without a chance to save anything more."""
        archive, self.service._archive = self.service._archive, None
        assert archive
        archive.close()
        await self.service.shutdown()
        return self.start(**results)

    def hold(self, node: str) -> asyncio.Event:
        """Make an agent work without end, and tell when it began."""
        began = asyncio.Event()

        async def execute(*_: object, **__: object) -> None:
            began.set()
            await asyncio.Event().wait()

        self.agents[node].execute = execute
        return began

    async def settle(self, run_id: UUID) -> RunResponse:
        task = self.service._records[run_id].task
        assert task
        await task
        return self.service.run(run_id)

    def called(self) -> list[str]:
        return [node for node in ALL if self.agents and self.agents[node].calls]


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


async def to_code_review(server: Server) -> UUID:
    run_id = server.service.start("Build it").workflow_id
    assert (await server.settle(run_id)).status is WorkflowStatus.APPROVAL_NEEDED
    return run_id


async def test_a_waiting_run_looks_the_same_and_can_be_approved(
    server: Server,
) -> None:
    run_id = await to_code_review(server)
    (server.root / "work" / str(run_id) / "a.py").write_text("x = 1")
    before = server.service.run(run_id)

    service = await server.restart()
    assert service.run(run_id) == before
    assert [run.workflow_id for run in service.list_runs()] == [run_id]

    service.decide(run_id, approve=True)
    documents = await server.settle(run_id)
    assert documents.status is WorkflowStatus.APPROVAL_NEEDED
    assert documents.events[-1].stage == "tier_5_deployment"
    assert server.called() == ["tier_5_docs"]  # Nothing was done and paid for twice

    service = await server.restart()
    service.decide(run_id, approve=True)
    done = await server.settle(run_id)
    assert (done.status, done.progress) == (WorkflowStatus.COMPLETED, 100)
    assert done.budget_used_tokens == 10 * len(PIPELINE)
    assert sum(event.tokens for event in done.events) == done.budget_used_tokens
    assert service.files(run_id)["a.py"][0].text == "x = 1"

    service = await server.restart()
    assert service.run(run_id) == done
    assert service.files(run_id)["a.py"][0].text == "x = 1"


async def test_a_run_goes_on_with_the_models_of_its_roles(server: Server) -> None:
    models = ("google:a", "openai:b")
    roles = {"tier_5_docs": "openai:c"}
    run_id = server.service.start(
        "Build it", models=models, role_models=roles
    ).workflow_id
    await server.settle(run_id)
    service = await server.restart()
    asked: list[dict[str, Any]] = []

    def without_the_key(**chosen: Any) -> Any:
        asked.append(chosen)

        def build(_: str) -> OrchestrationController:
            raise ConfigurationError("OPENAI_API_KEY", "the model needs a key")

        return build

    service._rebuild = without_the_key

    with pytest.raises(NotAwaitingApprovalError, match="OPENAI_API_KEY"):
        service.decide(run_id, approve=True)

    assert asked[0] == {"demo": False, "models": models, "role_models": roles}
    # Nothing is lost: with the key back, the person can still approve.
    assert service.run(run_id).status is WorkflowStatus.APPROVAL_NEEDED


async def test_a_waiting_run_can_be_sent_back_after_a_restart(server: Server) -> None:
    run_id = await to_code_review(server)
    service = await server.restart()

    service.send_back(run_id, "tier_3_engineer", "Use cents")
    run = await server.settle(run_id)

    assert run.status is WorkflowStatus.APPROVAL_NEEDED
    assert server.called() == ALL[7:12]


@pytest.mark.parametrize("how", ["restart", "crash"])
async def test_an_interrupted_run_waits_and_then_repeats_only_that_stage(
    server: Server, how: str
) -> None:
    run_id = server.service.start("Build it").workflow_id
    await asyncio.wait_for(server.hold("tier_3_engineer").wait(), 10)

    service = await getattr(server, how)()
    run = service.run(run_id)
    assert run.status is WorkflowStatus.INTERRUPTED
    assert run.running_stage is None
    assert run.completed_at is None
    assert run.events[-1].kind is EventKind.INTERRUPTED
    assert run.events[-1].stage == "tier_3_engineer"
    with pytest.raises(NotAwaitingApprovalError):
        service.decide(run_id, approve=True)

    service.continue_run(run_id)
    with pytest.raises(NotAwaitingApprovalError):
        service.continue_run(run_id)
    run = await server.settle(run_id)
    assert run.status is WorkflowStatus.APPROVAL_NEEDED
    assert server.called() == ALL[7:12]


async def test_a_run_that_had_finished_no_stage_starts_again(server: Server) -> None:
    run_id = server.service.start("Build it").workflow_id
    await asyncio.wait_for(server.hold(ALL[0]).wait(), 10)

    service = await server.crash()
    service.continue_run(run_id)

    assert (await server.settle(run_id)).status is WorkflowStatus.APPROVAL_NEEDED


async def test_a_run_interrupted_in_the_repair_goes_on_with_the_repair(
    server: Server,
) -> None:
    rejected = {**PASSING, "status": "REJECTED", "critical_issues": ["mypy: wrong"]}
    service = await server.restart(tier_3_static_analysis=[rejected])
    run_id = service.start("Build it").workflow_id
    await asyncio.wait_for(server.hold(DEVIATION_NODE).wait(), 10)

    service = await server.crash(**{DEVIATION_NODE: [route("tier_3_engineer")]})
    service.continue_run(run_id)
    began = server.hold("tier_3_engineer")
    await asyncio.wait_for(began.wait(), 10)

    # And once more, now just after the repair agent chose who fixes it
    service = await server.crash()
    service.continue_run(run_id)
    run = await server.settle(run_id)
    assert run.status is WorkflowStatus.APPROVAL_NEEDED
    assert server.called() == ALL[7:12]
    kinds = [event.kind for event in run.events]
    assert kinds.count(EventKind.RETURNED) == 1


async def test_comments_are_not_lost_when_the_repair_is_interrupted(
    server: Server,
) -> None:
    run_id = await to_code_review(server)
    began = server.hold("tier_3_engineer")
    server.service.send_back(run_id, "tier_3_engineer", "Use cents")
    await asyncio.wait_for(began.wait(), 10)

    service = await server.crash()
    service.continue_run(run_id)
    await server.settle(run_id)

    state = service._records[run_id].state
    assert state
    assert "Use cents" in state["user_request"]
    assert server.called() == ALL[7:12]


async def test_continuing_does_not_skip_an_approval(server: Server) -> None:
    """The server may stop after a stage ended and before the run paused."""
    run_id = await to_code_review(server)
    record = server.service._records[run_id]
    record.log.events.pop()
    record.log.running = "tier_5_docs"
    server.service._set(record, status=WorkflowStatus.IN_PROGRESS)

    service = await server.crash()
    status = service.continue_run(run_id)

    assert status.status is WorkflowStatus.APPROVAL_NEEDED
    assert server.called() == []
    service.decide(run_id, approve=True)
    assert (await server.settle(run_id)).events[-1].stage == "tier_5_deployment"


async def test_the_log_comes_back_and_the_month_counts_what_was_spent(
    server: Server,
) -> None:
    run_id = server.service.start("Build it").workflow_id
    began = server.hold("tier_1_validator")
    trace = server.service._records[run_id].trace.for_stage("tier_1_requirements")
    with trace.record(LogKind.MODEL, "gemini", "the prompt") as step:
        step.finish("the answer", tokens=(5, 6), cost_usd=0.25)
    unfinished = trace.record(LogKind.TOOL, "pytest", "pytest -q")
    unfinished.__enter__()
    await asyncio.wait_for(began.wait(), 10)

    service = await server.crash()

    done, cut = service.logs(run_id)
    assert (done.state, done.cost_usd) == ("done", 0.25)
    assert service.log_text(run_id, 0).result == "the answer"
    assert (cut.state, cut.seconds) == ("failed", None)
    assert "server stopped" in cut.note
    assert service.spent_this_month() == 0.25


async def test_a_run_without_its_files_does_not_go_on(server: Server) -> None:
    run_id = await to_code_review(server)
    service = await server.restart()
    (server.root / "work" / str(run_id)).rmdir()

    with pytest.raises(NotAwaitingApprovalError, match="files of this run are gone"):
        service.decide(run_id, approve=True)
    assert service.get(run_id).status is WorkflowStatus.APPROVAL_NEEDED


async def test_an_unreadable_run_does_not_hide_the_others(server: Server) -> None:
    run_id = await to_code_review(server)
    archive = server.service._archive
    assert archive
    archive._store.save("broken", "{}")

    service = await server.restart()

    assert [run.workflow_id for run in service.list_runs()] == [run_id]
