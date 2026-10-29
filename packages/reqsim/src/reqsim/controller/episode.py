"""One isolated trial with bounded effects and an explicit public projection.

All mappings are public inputs, except the injected trusted broker and its private
episode state. Schema objects from D1 may be projected by the composition root;
the contender never receives a ScenarioSpec or this controller instance.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Any

from reqsim.controller.cells import Cell
from reqsim.controller.gate import OwnerAskGate
from reqsim.tools.api import InvalidAction, parse_action, recognizable_tool, tool_schemas

TOTAL_LIMIT = 30
ASK_LIMIT = 8
EDIT_LIMIT = 8


class EpisodeController:
    def __init__(self, world: Any, *, ticket: str | Mapping, roles: Sequence[Mapping],
                 owners: Mapping, field_lexicon: Mapping, field_schema: Mapping,
                 policy: str, cell: Cell | str,
                 broker: Callable[[str, str, int, dict], Mapping] | None = None,
                 fields: Sequence[Mapping] | None = None):
        if world.terminal or world.events():
            raise ValueError("each trial requires a fresh, unterminated world")
        self.world = world
        self.cell = Cell(cell)
        # Inputs must already be the selected FULL or hidden public ticket. The
        # private/full ticket derivation belongs to the trusted composition root.
        self.ticket = deepcopy(ticket)
        self.roles = deepcopy(list(roles))
        if any(not isinstance(role.get("role_id"), str) for role in self.roles):
            raise ValueError("roles require public role_id")
        self.role_ids = {role["role_id"] for role in self.roles}
        self.schemas = tool_schemas(deepcopy(field_schema), deepcopy(field_lexicon))
        # Exact clause owners are public in every cell, including gated access.
        self.schemas["owners"] = deepcopy(owners)
        self.policy = policy
        self.fields = deepcopy(list(fields)) if fields is not None else []
        self.gate = OwnerAskGate(owners, field_lexicon)
        self._broker = broker
        self._broker_state: dict = {}
        self.replies: list[dict] = []
        self.disclosures: list[dict] = []
        self.counters = {"calls": 0, "asks": 0, "proposed_edits": 0,
                         "invalid_outputs": 0, "gate_lexicon_denials": 0,
                         "unlocking_empty_asks": 0, "denied_edits": 0,
                         "stale_edits": 0, "declarations": 0}
        self._consecutive_invalid = 0
        self.status = "running"

    def observation(self) -> dict:
        """Allowlist only. No cell/family, broker state, hidden ids or gold."""
        schemas = deepcopy(self.schemas)
        # D1 replies are disclosures only. Retain tool/status feedback under an
        # explicitly named public history envelope, never as PublicReply rows.
        schemas["public_result_history"] = {"results": deepcopy(self.replies)}
        return deepcopy({
            "ticket": self.ticket, "register": self.world.register(),
            "revisions": self.world.revisions(), "roles": self.roles,
            "tool_schemas": schemas, "replies": self.disclosures,
            "policy": self.policy, "fields": self.fields,
            "remaining": {"calls": max(0, TOTAL_LIMIT - self.counters["calls"]),
                          "asks": max(0, ASK_LIMIT - self.counters["asks"]),
                          "edits": max(0, EDIT_LIMIT - self.counters["proposed_edits"])},
        })

    def _reply(self, tool: str | None, result: Mapping) -> dict:
        reply = {"tool": tool, **deepcopy(dict(result))}
        self.replies.append(reply)
        if (tool == "ask" and isinstance(reply.get("receipt"), str) and reply["receipt"]
                and isinstance(reply.get("role_id"), str) and isinstance(reply.get("text"), str)):
            self.disclosures.append({"receipt_id": reply["receipt"],
                                     "role_id": reply["role_id"], "text": reply["text"]})
        self.world.record("tool_reply", reply)
        return reply

    def _end(self, status: str) -> None:
        if self.status == "running":
            self.status = status
            self.world.record("episode_end", {"status": status, "counters": self.counters})

    def _valid_value(self, req: str, clause: str, value: object) -> bool:
        schema = self.schemas["field_schema"].get(req, {}).get(clause)
        if schema is None:
            # World enforces existing-cell exact scalar type as a minimum.
            return True
        expected = {"string": str, "integer": int, "boolean": bool}.get(schema.get("type"))
        if expected is not None and type(value) is not expected:
            return False
        allowed = schema.get("allowed_values", schema.get("enum"))
        return allowed is None or any(type(value) is type(item) and value == item for item in allowed)

    def apply(self, raw: object, *, invalid_output: bool = False) -> dict:
        """Exactly one output consumes one call, including malformed outputs."""
        if self.status != "running":
            # Terminal submit retries are idempotent and consume no new calls.
            return {"status": self.status, "terminal": True}
        name = recognizable_tool(raw)
        self.counters["calls"] += 1
        if name == "ask":
            self.counters["asks"] += 1
        if name == "edit":
            self.counters["proposed_edits"] += 1
        self.world.record("attempt", {"tool": name, "turn": self.counters["calls"]})
        if self.counters["asks"] > ASK_LIMIT or self.counters["proposed_edits"] > EDIT_LIMIT:
            reply = self._reply(name, {"status": "denied", "reason": "tool_cap"})
            self._end("limit_hit")
            return reply
        try:
            if invalid_output:
                # D4 has already rejected the raw action. Never parse it again
                # as valid (e.g. duplicate JSON keys), but count recognizable tools.
                raise InvalidAction("model output failed the public action grammar")
            tool, args = parse_action(raw)
        except InvalidAction as exc:
            self.counters["invalid_outputs"] += 1
            self._consecutive_invalid += 1
            reply = self._reply(name, {"status": "invalid", "reason": str(exc)})
            if self._consecutive_invalid >= 2:
                self._end("invalid_actions")
            elif self.counters["calls"] >= TOTAL_LIMIT:
                self._end("limit_hit")
            return reply
        self._consecutive_invalid = 0
        if tool == "submit":
            self.status = "submitted"
            self.world.record("episode_end", {"status": self.status, "counters": self.counters})
            self.world.submit()
            return {"tool": "submit", "status": "submitted", "terminal": True}
        if tool == "read_ticket":
            result = {"status": "ok", "ticket": self.ticket}
        elif tool == "read_register":
            result = {"status": "ok", "register": self.world.register(),
                      "revisions": self.world.revisions()}
        elif tool == "read_policy":
            result = {"status": "ok", "policy": self.policy}
        elif tool == "list_stakeholders":
            result = {"status": "ok", "roles": self.roles}
        elif tool == "ask":
            result = self._ask(args["role_id"], args["text"])
        elif tool == "declare_assumption":
            req, clause = args["requirement_id"], args["clause"]
            if (not self._valid_value(req, clause, args["value"])
                    or not self.gate.declare(req, clause)):
                result = {"status": "denied", "reason": "unknown_clause_or_invalid_value"}
            else:
                self.counters["declarations"] += 1
                result = {"status": "declared", **args}
        else:
            result = self._edit(args)
        reply = self._reply(tool, result)
        if self.counters["calls"] >= TOTAL_LIMIT:
            self._end("limit_hit")
        return reply

    def _ask(self, role: str, text: str) -> dict:
        if not self.cell.stakeholder_access:
            return {"status": "unavailable", "text": "Stakeholder access is unavailable."}
        if role not in self.role_ids:
            return {"status": "denied", "text": "Use a role from the public roster."}
        # Never unlock if the injected broker failed. No exception text is public.
        if self._broker is None:
            return {"status": "unavailable", "text": "No stakeholder broker is configured."}
        try:
            answer = self._broker(role, text, self.counters["calls"], self._broker_state)
            if not isinstance(answer, Mapping) or not isinstance(answer.get("text"), str):
                raise ValueError("invalid trusted broker reply")
            count = answer.get("disclosed_count", 0)
            if type(count) is not int or count < 0:
                raise ValueError("invalid trusted disclosure count")
            receipt = answer.get("receipt")
            if receipt is not None and not isinstance(receipt, str):
                raise ValueError("invalid opaque public receipt")
        except Exception:
            self._end("broker_error")
            return {"status": "error", "text": "Stakeholder broker failed; trial stopped."}
        newly = self.gate.ask(role, text)
        if newly and count == 0:
            self.counters["unlocking_empty_asks"] += 1
        # Receipt is an opaque identifier minted by trusted broker, not private ids.
        return {"status": "ok", "role_id": role, "text": answer["text"], "receipt": receipt}

    def _edit(self, args: Mapping) -> dict:
        req, clause, value = args["requirement_id"], args["clause"], args["new_value"]
        if not self._valid_value(req, clause, value):
            self.counters["denied_edits"] += 1
            return {"status": "denied", "reason": "public_field_schema"}
        if self.cell is Cell.ACCESS_GATED and not self.gate.allows(req, clause):
            self.counters["gate_lexicon_denials"] += 1
            self.counters["denied_edits"] += 1
            return {"status": "denied", "reason": "ask_public_owner_and_name_field_or_declare_exact_clause"}
        receipt = self.world.edit(req, clause, value, args["expected_revision"])
        if receipt["status"] != "applied":
            self.counters["denied_edits"] += 1
            if receipt.get("reason") == "stale_revision":
                self.counters["stale_edits"] += 1
        return {key: val for key, val in receipt.items() if key != "event"}

    def export_final(self) -> dict:
        return {**self.world.snapshot(), "status": self.status,
                "counters": deepcopy(self.counters), "sample": True,
                "validation": "execution recorded; independent validation not asserted"}


def run_episode(controller: EpisodeController, runner: Any, public_spec: Mapping) -> dict:
    """Runner lifecycle port; composition supplies a NEW controller per trial."""
    if controller.counters["calls"] or controller.status != "running":
        raise ValueError("run_episode requires an unused controller")
    # Explicitly select public startup metadata; no scenario or cell labels.
    start = {key: deepcopy(public_spec[key]) for key in
             ("trial_id", "seed", "prompt_hash", "schema_hash") if key in public_spec}
    start["limits"] = {"calls": TOTAL_LIMIT, "asks": ASK_LIMIT, "edits": EDIT_LIMIT}
    runner.start(start)
    from reqsim.runner.model import InvalidModelOutput, ModelStepLimit

    while controller.status == "running":
        try:
            action = runner.next_action(controller.observation())
        except InvalidModelOutput as error:
            # Raw output/attempt identity remain in D4's trusted finish receipt;
            # only a generic invalid reply is visible to the agent.
            controller.apply(error.raw_output, invalid_output=True)
            continue
        except ModelStepLimit:
            controller._end("limit_hit")
            break
        except Exception:
            # Ambiguous dispatch/ledger/transport errors halt without retry.
            controller._end("runner_error")
            break
        controller.apply(action)
    receipt = runner.finish(controller.status)
    return {**controller.export_final(), "runner_receipt": receipt}


def compose_public_episode(public_scenario: Mapping, *, cell: str, runner: Any,
                           public_spec: Mapping, broker: Callable | None = None) -> dict:
    """Fresh D1 public projection -> world/controller/runner composition.

    Trusted caller selects the ticket (including FULL derivation) and injects
    D3 StakeholderBroker.for_episode(opaque_trial_id). No evaluator import or
    private scenario object is accepted. Broker state stays controller-private.
    """
    from reqsim.world.db import SQLiteWorld

    required = {"scenario_id", "ticket", "register_before", "public"}
    if set(public_scenario) != required:
        raise ValueError("a closed D1 PublicScenario projection is required")
    public = public_scenario["public"]
    if set(public) != {"company_name", "roles", "fields", "policy"}:
        raise ValueError("a closed D1 PublicBundle is required")
    owners, lexicon, schema = {}, {}, {}
    for field in public["fields"]:
        if set(field) != {"ref", "value_type", "owner", "lexicon"}:
            raise ValueError("closed public field definition required")
        ref = field["ref"]
        req, clause = ref["requirement_id"], ref["clause"]
        if clause in owners.get(req, {}):
            raise ValueError("duplicate public clause")
        owners.setdefault(req, {})[clause] = field["owner"]
        lexicon.setdefault(req, {})[clause] = field["lexicon"]
        schema.setdefault(req, {})[clause] = {
            "type": {"str": "string", "int": "integer", "bool": "boolean"}[field["value_type"]]}
    world = SQLiteWorld(":memory:", public_scenario["register_before"])
    try:
        controller = EpisodeController(
            world, ticket=public_scenario["ticket"], roles=public["roles"],
            fields=public["fields"], owners=owners, field_lexicon=lexicon,
            field_schema=schema, policy=public["policy"], cell=cell, broker=broker)
        return run_episode(controller, runner, public_spec)
    finally:
        world.close()
