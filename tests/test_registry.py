from dataclasses import replace
import unittest
from uuid import uuid4

from pydantic import ConfigDict, ValidationError

from brain.policy import ActionClass, Decision, PolicyContext, PolicyResult, Reason
from brain.registry import (
    ActionPlan,
    AgentRegistry,
    AgentSpec,
    AgentToolForbiddenError,
    AppOpenArgs,
    AppOpenResult,
    ArgumentValidationError,
    CycleError,
    DuplicateAgentError,
    DuplicateEffectError,
    DuplicateStepError,
    DuplicateToolError,
    EffectClass,
    ExecutionPermissionError,
    MAX_PLAN_STEPS,
    MissingVerifierError,
    NonZeroCostError,
    OP_TO_ACTION_CLASS,
    PROHIBITED_ACTION_CLASSES,
    PlanStep,
    PlanValidationError,
    PolicyRejectedError,
    ProhibitedToolError,
    RegistryError,
    SelfDependencyError,
    StrictModel,
    SyntheticTimeoutError,
    TimeoutExceededError,
    ToolRegistry,
    ToolSpec,
    UnknownAgentError,
    UnknownDependencyError,
    UnknownToolError,
    ValidatedStep,
    VersionMismatchError,
    build_synthetic_registry,
    resolve_op_action,
    validate_plan,
)

_DIGEST_A = "a" * 64
_DIGEST_B = "b" * 64


def _valid_ctx(**overrides) -> PolicyContext:
    base = PolicyContext(
        authenticated=True,
        policy_current=True,
        scope_valid=True,
        target_current=True,
        standing_rule_valid=True,
        destination_authorized=True,
        emergency_stopped=False,
        device_revoked=False,
        now_ms=1_000,
        expires_at_ms=5_000,
    )
    return replace(base, **overrides) if overrides else base


class _BadModel(StrictModel):
    value: int


class _NonStrictModel(AppOpenArgs):
    model_config = {"extra": "allow", "strict": False}


class _UnfrozenStrictModel(AppOpenArgs):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=False)


class RegistryContractTests(unittest.TestCase):
    def setUp(self):
        self.tools, self.agents, self.executor = build_synthetic_registry()
        self.ctx = _valid_ctx()

    def _step(
        self,
        step_id: str,
        tool_id: str,
        args: dict,
        *,
        version: int = 1,
        agent_id: str = "executor",
        depends_on: list[str] | None = None,
        timeout_ms: int = 1_000,
        target_hint: str | None = None,
    ) -> PlanStep:
        return PlanStep(
            step_id=step_id,
            depends_on=depends_on or [],
            tool_id=tool_id,
            tool_version=version,
            agent_id=agent_id,
            args=args,
            timeout_ms=timeout_ms,
            target_hint=target_hint,
        )

    def test_all_12_op_mappings_and_unknown_ops(self):
        expected = {
            "alarm.set": ActionClass.LOCAL_REMINDER,
            "reminder.set": ActionClass.LOCAL_REMINDER,
            "chat.reply": ActionClass.MESSAGE_SEND,
            "message.draft": ActionClass.LOCAL_DRAFT,
            "message.send": ActionClass.MESSAGE_SEND,
            "mail.send": ActionClass.EMAIL_SEND,
            "screen.explain": ActionClass.SCREEN_CAPTURE,
            "research.lookup": ActionClass.PUBLIC_SEARCH,
            "app.open": ActionClass.APP_LAUNCH,
            "file.read": ActionClass.LOCAL_READ,
            "file.write": ActionClass.FILE_MUTATION,
            "file.upload": ActionClass.UPLOAD,
        }
        self.assertEqual(dict(OP_TO_ACTION_CLASS), expected)
        for op, action in expected.items():
            self.assertIs(resolve_op_action(op), action)

        for unknown in (
            "purchase",
            "financial_transaction",
            "security_setting_change",
            "unknown.op",
            "alarm.set ",
            "",
            None,
            42,
        ):
            with self.subTest(unknown=unknown):
                self.assertIsNone(resolve_op_action(unknown))

    def test_prohibited_and_nonzero_cost_tool_registration_rejected(self):
        for action in PROHIBITED_ACTION_CLASSES:
            with self.subTest(action=action):
                with self.assertRaises(ProhibitedToolError):
                    ToolSpec(
                        "custom.tool", 1, action, EffectClass.MUTATING,
                        AppOpenArgs, AppOpenResult, 1_000,
                    )

        for alias in ("purchase.submit", "upi://pay", "disable_firewall"):
            with self.subTest(alias=alias):
                with self.assertRaises(ProhibitedToolError):
                    ToolSpec(
                        alias, 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                        AppOpenArgs, AppOpenResult, 1_000,
                    )

        for bad_cost in (1, -1, True, False, 1.5, "0"):
            with self.subTest(bad_cost=bad_cost):
                with self.assertRaises(NonZeroCostError):
                    ToolSpec(
                        "paid.tool", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                        AppOpenArgs, AppOpenResult, 1_000, cost_paise=bad_cost,  # type: ignore[arg-type]
                    )

    def test_tool_spec_bounds_and_registry_uniqueness(self):
        with self.assertRaises(ValueError):
            ToolSpec(
                "bad.model", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                _NonStrictModel, AppOpenResult, 1_000,
            )
        with self.assertRaises(ValueError):
            ToolSpec(
                "bad.timeout", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                AppOpenArgs, AppOpenResult, 60_001,
            )
        with self.assertRaises(ValueError):
            ToolSpec(
                "zero.timeout", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                AppOpenArgs, AppOpenResult, 0,
            )
        with self.assertRaises(DuplicateToolError):
            self.tools.register(self.tools.get("app.open", 1))
        with self.assertRaises(UnknownToolError):
            self.tools.get("missing.tool", 1)
        with self.assertRaises(VersionMismatchError):
            self.tools.get("app.open", 2)

    def test_plan_step_count_bounds(self):
        with self.assertRaises(ValidationError):
            ActionPlan(steps=[])
        too_many = [
            self._step(f"s{i}", "app.open", {"app_id": "notes.app"})
            for i in range(MAX_PLAN_STEPS + 1)
        ]
        with self.assertRaises(ValidationError):
            ActionPlan(steps=too_many)
        exactly_max = ActionPlan(steps=too_many[:MAX_PLAN_STEPS])
        validated = validate_plan(exactly_max, self.tools, self.agents, self.ctx)
        self.assertEqual(len(validated.execution_order), MAX_PLAN_STEPS)

    def test_duplicate_step_missing_dep_self_dep_and_cycles(self):
        dup = ActionPlan(
            steps=[
                self._step("s1", "app.open", {"app_id": "notes.app"}),
                self._step("s1", "app.open", {"app_id": "calc.app"}),
            ]
        )
        with self.assertRaises(DuplicateStepError):
            validate_plan(dup, self.tools, self.agents, self.ctx)

        missing = ActionPlan(
            steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, depends_on=["ghost"])]
        )
        with self.assertRaises(UnknownDependencyError):
            validate_plan(missing, self.tools, self.agents, self.ctx)

        self_dep = ActionPlan(
            steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, depends_on=["s1"])]
        )
        with self.assertRaises(SelfDependencyError):
            validate_plan(self_dep, self.tools, self.agents, self.ctx)

        cycle = ActionPlan(
            steps=[
                self._step("a", "app.open", {"app_id": "notes.app"}, depends_on=["c"]),
                self._step("b", "app.open", {"app_id": "notes.app"}, depends_on=["a"]),
                self._step("c", "app.open", {"app_id": "notes.app"}, depends_on=["b"]),
            ]
        )
        with self.assertRaises(CycleError):
            validate_plan(cycle, self.tools, self.agents, self.ctx)

    def test_deterministic_topological_order(self):
        plan = ActionPlan(
            steps=[
                self._step("s3", "app.open", {"app_id": "a.app"}, depends_on=["s2", "s1"]),
                self._step("s2", "app.open", {"app_id": "b.app"}),
                self._step("s1", "app.open", {"app_id": "c.app"}),
            ]
        )
        validated = validate_plan(plan, self.tools, self.agents, self.ctx)
        self.assertEqual(validated.execution_order, ("s1", "s2", "s3"))

    def test_version_mismatch_and_timeout_overflow(self):
        bad_ver = ActionPlan(
            steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, version=2)]
        )
        with self.assertRaises(VersionMismatchError):
            validate_plan(bad_ver, self.tools, self.agents, self.ctx)

        bad_timeout = ActionPlan(
            steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, timeout_ms=5_001)]
        )
        with self.assertRaises(TimeoutExceededError):
            validate_plan(bad_timeout, self.tools, self.agents, self.ctx)

    def test_strict_arg_validation_and_override_rejection(self):
        bad_cases = (
            ("alarm.set", {"alarm_id": str(uuid4()), "trigger_at_ms": True, "label": "wake"}),
            ("alarm.set", {"alarm_id": "not-a-uuid", "trigger_at_ms": 100, "label": "wake"}),
            ("alarm.set", {"alarm_id": str(uuid4()), "trigger_at_ms": 100, "label": "wake", "extra": 1}),
            ("app.open", {"app_id": "notes.app", "action_class": "local_read"}),
            ("app.open", {"app_id": "notes.app", "cost_paise": 0}),
            ("app.open", {"app_id": "notes.app", "policy": "allow"}),
            (
                "file.write",
                {"folder": "docs", "file_ref": str(uuid4()), "content_digest": "A" * 64, "byte_length": 10},
            ),
            (
                "file.write",
                {"folder": "docs", "file_ref": str(uuid4()), "content_digest": _DIGEST_A, "byte_length": False},
            ),
            ("research.lookup", {"query": "python", "max_results": True}),
            ("app.open", {"app_id": "  padded  "}),
        )
        for tool_id, args in bad_cases:
            with self.subTest(tool_id=tool_id, args=args):
                plan = ActionPlan(steps=[self._step("s1", tool_id, args)])
                with self.assertRaises(ArgumentValidationError):
                    validate_plan(plan, self.tools, self.agents, self.ctx)

        with self.assertRaises(ValidationError):
            PlanStep(
                step_id="s1",
                tool_id="app.open",
                tool_version=True,  # type: ignore[arg-type]
                agent_id="executor",
                args={"app_id": "notes.app"},
                timeout_ms=100,
            )

    def test_target_hint_prohibited_alias_and_policy_precedence(self):
        expired = _valid_ctx(now_ms=5_000, expires_at_ms=5_000)
        plan = ActionPlan(
            steps=[
                self._step("s1", "app.open", {"app_id": "notes.app"}),
                self._step(
                    "s2",
                    "app.open",
                    {"app_id": "settings"},
                    target_hint="ms-settings:windowsdefender",
                ),
            ]
        )
        with self.assertRaises(PolicyRejectedError) as cm:
            validate_plan(plan, self.tools, self.agents, expired)
        self.assertIs(cm.exception.decision, Decision.BLOCK)
        self.assertIs(cm.exception.reason, Reason.ACTION_BLOCKED)
        self.assertEqual(cm.exception.step_id, "s2")

        # Prohibited tool_id in plan is blocked even though unregistered.
        alias_plan = ActionPlan(
            steps=[self._step("s1", "upi://pay", {"amount": 10})]
        )
        with self.assertRaises(PolicyRejectedError) as cm2:
            validate_plan(alias_plan, self.tools, self.agents, self.ctx)
        self.assertIs(cm2.exception.decision, Decision.BLOCK)
        self.assertIs(cm2.exception.reason, Reason.ACTION_BLOCKED)

    def test_ask_plan_collection_and_mixed_deny_rejection(self):
        plan = ActionPlan(
            steps=[
                self._step("s1", "app.open", {"app_id": "notes.app"}),
                self._step(
                    "s2",
                    "file.write",
                    {
                        "folder": "docs",
                        "file_ref": str(uuid4()),
                        "content_digest": _DIGEST_A,
                        "byte_length": 4,
                    },
                    depends_on=["s1"],
                ),
                self._step(
                    "s3",
                    "message.send",
                    {
                        "contact_id": "contact-1",
                        "body_ref": str(uuid4()),
                        "expires_at_ms": 9_000,
                    },
                    depends_on=["s2"],
                ),
            ]
        )
        validated = validate_plan(plan, self.tools, self.agents, self.ctx)
        self.assertTrue(validated.requires_approval)
        self.assertEqual(validated.ask_step_ids, ("s2", "s3"))

        expired = _valid_ctx(now_ms=9_000, expires_at_ms=5_000)
        with self.assertRaises(PolicyRejectedError) as cm:
            validate_plan(plan, self.tools, self.agents, expired)
        self.assertIs(cm.exception.decision, Decision.DENY)
        self.assertIs(cm.exception.reason, Reason.REQUEST_EXPIRED)

    def test_missing_or_non_readonly_verifier_rejected(self):
        custom_tools = ToolRegistry(
            (
                ToolSpec(
                    "file.write", 1, ActionClass.FILE_MUTATION, EffectClass.MUTATING,
                    _BadModel, _BadModel, 1_000, verifier_tool_id=None,
                ),
            )
        )
        custom_agents = AgentRegistry.default(executor_tools=frozenset({"file.write"}))
        plan = ActionPlan(steps=[self._step("s1", "file.write", {"value": 1})])
        with self.assertRaises(MissingVerifierError):
            validate_plan(plan, custom_tools, custom_agents, self.ctx)

        non_ro_tools = ToolRegistry(
            (
                ToolSpec(
                    "file.write", 1, ActionClass.FILE_MUTATION, EffectClass.MUTATING,
                    _BadModel, _BadModel, 1_000, verifier_tool_id="fake.verify",
                ),
                ToolSpec(
                    "fake.verify", 1, ActionClass.FILE_MUTATION, EffectClass.MUTATING,
                    _BadModel, _BadModel, 1_000,
                ),
            )
        )
        with self.assertRaises(MissingVerifierError):
            validate_plan(plan, non_ro_tools, custom_agents, self.ctx)

    def test_agent_registry_allowlist_and_non_executor_refusal(self):
        self.assertEqual(
            {spec.agent_id for spec in self.agents.list_specs()},
            {"orchestrator", "planner", "security", "executor", "verifier"},
        )
        with self.assertRaises(DuplicateAgentError):
            self.agents.register(AgentSpec("planner", frozenset(), False))
        with self.assertRaises(ExecutionPermissionError):
            self.agents.register(AgentSpec("rogue", frozenset({"app.open"}), can_execute=True))
        with self.assertRaises(UnknownAgentError):
            validate_plan(
                ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, agent_id="ghost")]),
                self.tools,
                self.agents,
                self.ctx,
            )
        with self.assertRaises(AgentToolForbiddenError):
            validate_plan(
                ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, agent_id="planner")]),
                self.tools,
                self.agents,
                self.ctx,
            )

        validated = validate_plan(
            ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"})]),
            self.tools,
            self.agents,
            self.ctx,
        )
        step = validated.steps["s1"]
        for non_exec in ("orchestrator", "planner", "security", "verifier"):
            with self.subTest(non_exec=non_exec):
                with self.assertRaises(ExecutionPermissionError):
                    self.executor.execute(step, agent_id=non_exec)

        verify_plan = validate_plan(
            ActionPlan(
                steps=[
                    self._step(
                        "v1",
                        "synthetic.verify",
                        {"effect_key": "k1", "expected_digest": _DIGEST_A},
                        agent_id="verifier",
                    )
                ]
            ),
            self.tools,
            self.agents,
            self.ctx,
        )
        with self.assertRaises(ExecutionPermissionError):
            self.executor.execute(verify_plan.steps["v1"])

    def test_synthetic_execution_all_12_ops(self):
        uid = str(uuid4())
        cases = (
            ("alarm.set", {"alarm_id": uid, "trigger_at_ms": 1_234, "label": "wake"}),
            ("reminder.set", {"reminder_id": uid, "due_at_ms": 2_000, "text_ref": uid, "timezone": "Asia/Kolkata"}),
            ("chat.reply", {"contact_id": "c1", "thread_id": uid, "body_ref": uid}),
            ("message.draft", {"contact_id": "c1", "body_ref": uid}),
            ("message.send", {"contact_id": "c1", "body_ref": uid, "expires_at_ms": 9_000}),
            ("mail.send", {"recipient": "dest-1", "subject_ref": uid, "body_ref": uid, "expires_at_ms": 9_000}),
            ("screen.explain", {"app_id": "notes.app", "revision_id": uid}),
            ("research.lookup", {"query": "mikasa", "max_results": 2}),
            ("app.open", {"app_id": "notes.app"}),
            ("file.read", {"folder": "docs", "file_ref": uid}),
            ("file.write", {"folder": "docs", "file_ref": uid, "content_digest": _DIGEST_A, "byte_length": 12}),
            (
                "file.upload",
                {
                    "folder": "docs",
                    "file_ref": uid,
                    "destination": "dest-1",
                    "content_digest": _DIGEST_B,
                    "byte_limit": 100,
                    "expires_at_ms": 9_000,
                },
            ),
        )
        for tool_id, args in cases:
            with self.subTest(tool_id=tool_id):
                plan = ActionPlan(steps=[self._step(f"step-{tool_id}", tool_id, args)])
                validated = validate_plan(plan, self.tools, self.agents, self.ctx)
                step = validated.steps[f"step-{tool_id}"]
                output = self.executor.execute(
                    step,
                    approved=(step.policy_result.decision is Decision.ASK),
                )
                self.assertIsNotNone(output)
        self.assertEqual(len(self.executor.invocations), 12)

    def test_synthetic_fault_flags_timeout_and_readback(self):
        uid = str(uuid4())
        plan = ActionPlan(
            steps=[
                self._step(
                    "w1",
                    "file.write",
                    {
                        "folder": "docs",
                        "file_ref": uid,
                        "content_digest": _DIGEST_A,
                        "byte_length": 5,
                    },
                )
            ]
        )
        validated = validate_plan(plan, self.tools, self.agents, self.ctx)

        self.executor.return_timeout = True
        with self.assertRaises(SyntheticTimeoutError):
            self.executor.execute(validated.steps["w1"], effect_key="eff-1", approved=True)

        # Effect was recorded before timeout so readback can reconcile it.
        reconciled = self.executor.verify_effect("eff-1", _DIGEST_A)
        self.assertTrue(reconciled.verified)
        self.assertEqual(reconciled.observed_digest, _DIGEST_A)

        mismatched = self.executor.verify_effect("eff-1", _DIGEST_B)
        self.assertFalse(mismatched.verified)

        unknown = self.executor.verify_effect("eff-missing", _DIGEST_A)
        self.assertFalse(unknown.verified)
        self.assertIsNone(unknown.observed_digest)

        self.executor.fail_readback = True
        failed_rb = self.executor.verify_effect("eff-1", _DIGEST_A)
        self.assertFalse(failed_rb.verified)
        self.assertIsNone(failed_rb.observed_digest)

    def test_target_bearing_arg_scanning_and_free_text_exemption(self):
        uid = str(uuid4())
        blocked_cases = (
            ("app.open", {"app_id": "ms-settings:windowsdefender"}),
            ("screen.explain", {"app_id": "ms-settings:privacy", "revision_id": uid}),
            (
                "file.upload",
                {
                    "folder": "docs",
                    "file_ref": uid,
                    "destination": "upi://pay",
                    "content_digest": _DIGEST_A,
                    "byte_limit": 100,
                    "expires_at_ms": 9_000,
                },
            ),
            (
                "file.upload",
                {
                    "folder": "c:\\tools\\disable_firewall.ps1",
                    "file_ref": uid,
                    "destination": "dest-1",
                    "content_digest": _DIGEST_A,
                    "byte_limit": 100,
                    "expires_at_ms": 9_000,
                },
            ),
            ("file.read", {"folder": "disable_firewall", "file_ref": uid}),
            (
                "file.write",
                {"folder": "install_root_ca", "file_ref": uid, "content_digest": _DIGEST_A, "byte_length": 4},
            ),
            (
                "mail.send",
                {"recipient": "upi://pay", "subject_ref": uid, "body_ref": uid, "expires_at_ms": 9_000},
            ),
            (
                "message.send",
                {"contact_id": "upi://pay", "body_ref": uid, "expires_at_ms": 9_000},
            ),
            (
                "chat.reply",
                {"contact_id": "upi://pay", "thread_id": uid, "body_ref": uid},
            ),
            (
                "message.draft",
                {"contact_id": "upi://pay", "body_ref": uid},
            ),
        )
        for tool_id, args in blocked_cases:
            with self.subTest(tool_id=tool_id, args=args):
                plan = ActionPlan(steps=[self._step("s1", tool_id, args)])
                with self.assertRaises(PolicyRejectedError) as cm:
                    validate_plan(plan, self.tools, self.agents, self.ctx)
                self.assertIs(cm.exception.decision, Decision.BLOCK)
                self.assertIs(cm.exception.reason, Reason.ACTION_BLOCKED)

        # Free-text research query is excluded from target-arg blocking.
        research_plan = ActionPlan(
            steps=[self._step("r1", "research.lookup", {"query": "how does upi://pay work"})]
        )
        validated = validate_plan(research_plan, self.tools, self.agents, self.ctx)
        self.assertIs(validated.steps["r1"].policy_result.decision, Decision.ALLOW)

    def test_prepass_block_beats_lookup_arg_timeout_agent_verifier_and_ctrl_char_errors(self):
        uid = str(uuid4())
        cases = (
            (
                "unknown_before_block",
                [
                    self._step("s1", "missing.tool", {}),
                    self._step("s2", "upi://pay", {}),
                ],
                "s2",
            ),
            (
                "bad_args_before_block",
                [
                    self._step("s1", "alarm.set", {"alarm_id": uid, "trigger_at_ms": True, "label": "x"}),
                    self._step("s2", "app.open", {"app_id": "ms-settings:windowsdefender"}),
                ],
                "s2",
            ),
            (
                "timeout_before_block",
                [
                    self._step("s1", "app.open", {"app_id": "notes.app"}, timeout_ms=9_999),
                    self._step("s2", "app.open", {"app_id": "notes.app"}, target_hint="disable_firewall"),
                ],
                "s2",
            ),
            (
                "agent_before_block",
                [
                    self._step("s1", "app.open", {"app_id": "notes.app"}, agent_id="planner"),
                    self._step("s2", "app.open", {"app_id": "notes.app"}, target_hint="purchase\x00.txt"),
                ],
                "s2",
            ),
        )
        for name, steps, blocked_id in cases:
            with self.subTest(case=name):
                with self.assertRaises(PolicyRejectedError) as cm:
                    validate_plan(ActionPlan(steps=steps), self.tools, self.agents, self.ctx)
                self.assertIs(cm.exception.decision, Decision.BLOCK)
                self.assertIs(cm.exception.reason, Reason.ACTION_BLOCKED)
                self.assertEqual(cm.exception.step_id, blocked_id)

        expired = _valid_ctx(now_ms=5_000, expires_at_ms=5_000)
        for name, steps in (
            (
                "block_then_deny",
                [
                    self._step("s1", "app.open", {"app_id": "notes.app"}, target_hint="upi://pay"),
                    self._step("s2", "app.open", {"app_id": "notes.app"}),
                ],
            ),
            (
                "deny_then_block",
                [
                    self._step("s1", "app.open", {"app_id": "notes.app"}),
                    self._step("s2", "app.open", {"app_id": "notes.app"}, target_hint="upi://pay"),
                ],
            ),
        ):
            with self.subTest(case=name):
                with self.assertRaises(PolicyRejectedError) as cm:
                    validate_plan(ActionPlan(steps=steps), self.tools, self.agents, expired)
                self.assertIs(cm.exception.decision, Decision.BLOCK)

    def test_immutability_and_executor_rechecks_and_approval_gate(self):
        with self.assertRaises(ValueError):
            ToolSpec(
                "unfrozen.tool", 1, ActionClass.LOCAL_READ, EffectClass.READ_ONLY,
                _UnfrozenStrictModel, AppOpenResult, 1_000,
            )

        validated = validate_plan(
            ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"})]),
            self.tools,
            self.agents,
            self.ctx,
        )
        step = validated.steps["s1"]
        with self.assertRaises(ValidationError):
            step.args.app_id = "mutated"  # type: ignore[misc]

        with self.assertRaises(TypeError):
            self.executor.execute("not-a-step")  # type: ignore[arg-type]

        with self.assertRaises(TypeError):
            self.executor.execute(replace(step, args={"app_id": "notes.app"}))  # type: ignore[arg-type]

        for forged_decision, forged_reason in (
            (Decision.DENY, Reason.REQUEST_EXPIRED),
            (Decision.BLOCK, Reason.ACTION_BLOCKED),
        ):
            forged = replace(step, policy_result=PolicyResult(forged_decision, forged_reason))
            with self.assertRaises(PolicyRejectedError) as cm:
                self.executor.execute(forged)
            self.assertIs(cm.exception.decision, forged_decision)

        forged_tool = replace(step, tool_id="upi://pay")
        with self.assertRaises(PolicyRejectedError) as cm:
            self.executor.execute(forged_tool)
        self.assertIs(cm.exception.decision, Decision.BLOCK)

        forged_hint = replace(step, target_hint="disable_firewall")
        with self.assertRaises(PolicyRejectedError) as cm:
            self.executor.execute(forged_hint)
        self.assertIs(cm.exception.decision, Decision.BLOCK)

        forged_args = replace(step, args=AppOpenArgs.model_construct(app_id="ms-settings:privacy"))
        with self.assertRaises(PolicyRejectedError) as cm:
            self.executor.execute(forged_args)
        self.assertIs(cm.exception.decision, Decision.BLOCK)

        # ASK step requires strict approved=True.
        uid = str(uuid4())
        ask_plan = validate_plan(
            ActionPlan(
                steps=[
                    self._step(
                        "w1",
                        "file.write",
                        {"folder": "docs", "file_ref": uid, "content_digest": _DIGEST_A, "byte_length": 4},
                    )
                ]
            ),
            self.tools,
            self.agents,
            self.ctx,
        )
        ask_step = ask_plan.steps["w1"]
        for bad_approved in (False, 1, "yes"):
            with self.subTest(approved=bad_approved):
                with self.assertRaises(PolicyRejectedError) as cm:
                    self.executor.execute(ask_step, approved=bad_approved)  # type: ignore[arg-type]
                self.assertIs(cm.exception.decision, Decision.ASK)
        self.assertIsNotNone(self.executor.execute(ask_step, approved=True))

    def test_duplicate_effect_key_rejected_without_overwrite(self):
        uid = str(uuid4())
        validated = validate_plan(
            ActionPlan(
                steps=[
                    self._step(
                        "w1",
                        "file.write",
                        {"folder": "docs", "file_ref": uid, "content_digest": _DIGEST_A, "byte_length": 4},
                    )
                ]
            ),
            self.tools,
            self.agents,
            self.ctx,
        )
        step = validated.steps["w1"]
        self.executor.execute(step, effect_key="eff-dup", approved=True)
        with self.assertRaises(DuplicateEffectError) as cm:
            self.executor.execute(step, effect_key="eff-dup", approved=True)
        self.assertIsInstance(cm.exception, RegistryError)
        self.assertIsInstance(cm.exception, ValueError)
        self.assertEqual(len(self.executor.invocations), 1)
        self.assertEqual(self.executor.effects["eff-dup"], _DIGEST_A)

    def test_model_construct_bounds_and_extra_plan_field_rejected(self):
        with self.assertRaises(ValidationError):
            ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"})], extra_field=1)  # type: ignore[call-arg]

        with self.assertRaises(PlanValidationError):
            validate_plan("not-a-plan", self.tools, self.agents, self.ctx)  # type: ignore[arg-type]

        bad_plans = (
            ActionPlan.model_construct(steps=["not-a-step"]),
            ActionPlan.model_construct(
                steps=[
                    PlanStep.model_construct(
                        step_id=123,
                        depends_on=[],
                        tool_id="app.open",
                        tool_version=1,
                        agent_id="executor",
                        args={"app_id": "notes.app"},
                        timeout_ms=1_000,
                        target_hint=None,
                    )
                ]
            ),
            ActionPlan.model_construct(
                steps=[
                    PlanStep.model_construct(
                        step_id="s1",
                        depends_on=("s0",),
                        tool_id="app.open",
                        tool_version=1,
                        agent_id="executor",
                        args={"app_id": "notes.app"},
                        timeout_ms=1_000,
                        target_hint=None,
                    )
                ]
            ),
            ActionPlan.model_construct(
                steps=[
                    PlanStep.model_construct(
                        step_id="s1",
                        depends_on=[],
                        tool_id="app.open",
                        tool_version=1,
                        agent_id="executor",
                        args={"app_id": "notes.app"},
                        timeout_ms=True,
                        target_hint=None,
                    )
                ]
            ),
            ActionPlan.model_construct(
                steps=[
                    PlanStep.model_construct(
                        step_id="s1",
                        depends_on=[],
                        tool_id="app.open",
                        tool_version=1,
                        agent_id="executor",
                        args={"app_id": "notes.app"},
                        timeout_ms=0,
                        target_hint=None,
                    )
                ]
            ),
            ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, target_hint="a" * 257)]),
            ActionPlan(steps=[self._step("s1", "app.open", {"app_id": "notes.app"}, target_hint="notes\napp")]),
        )
        for bad_plan in bad_plans:
            with self.subTest(bad_plan=bad_plan):
                with self.assertRaises(PlanValidationError):
                    validate_plan(bad_plan, self.tools, self.agents, self.ctx)

    def test_step_level_expiry_and_standing_rule_and_misc_cleanup(self):
        uid = str(uuid4())
        for tool_id, args in (
            ("message.send", {"contact_id": "c1", "body_ref": uid, "expires_at_ms": 1_000}),
            ("mail.send", {"recipient": "dest-1", "subject_ref": uid, "body_ref": uid, "expires_at_ms": 500}),
            (
                "file.upload",
                {
                    "folder": "docs",
                    "file_ref": uid,
                    "destination": "dest-1",
                    "content_digest": _DIGEST_A,
                    "byte_limit": 100,
                    "expires_at_ms": 1_000,
                },
            ),
        ):
            with self.subTest(tool_id=tool_id):
                plan = ActionPlan(steps=[self._step("s1", tool_id, args)])
                with self.assertRaises(PolicyRejectedError) as cm:
                    validate_plan(plan, self.tools, self.agents, self.ctx)
                self.assertIs(cm.exception.decision, Decision.DENY)
                self.assertIs(cm.exception.reason, Reason.REQUEST_EXPIRED)

        # alarm.set and reminder.set require standing rule.
        no_rule_ctx = _valid_ctx(standing_rule_valid=False)
        for tool_id, args in (
            ("alarm.set", {"alarm_id": uid, "trigger_at_ms": 2_000, "label": "wake"}),
            ("reminder.set", {"reminder_id": uid, "due_at_ms": 2_000, "text_ref": uid, "timezone": "UTC"}),
        ):
            with self.subTest(standing_rule_tool=tool_id):
                validated = validate_plan(
                    ActionPlan(steps=[self._step("s1", tool_id, args)]),
                    self.tools,
                    self.agents,
                    no_rule_ctx,
                )
                step = validated.steps["s1"]
                self.assertIs(step.policy_result.decision, Decision.ASK)
                self.assertIs(step.policy_result.reason, Reason.STANDING_RULE_REQUIRED)
                with self.assertRaises(PolicyRejectedError):
                    self.executor.execute(step)

        # 2-node cycle rejected.
        two_cycle = ActionPlan(
            steps=[
                self._step("a", "app.open", {"app_id": "notes.app"}, depends_on=["b"]),
                self._step("b", "app.open", {"app_id": "notes.app"}, depends_on=["a"]),
            ]
        )
        with self.assertRaises(CycleError):
            validate_plan(two_cycle, self.tools, self.agents, self.ctx)

        # Duplicate depends_on deduplicated.
        dup_deps = validate_plan(
            ActionPlan(
                steps=[
                    self._step("s1", "app.open", {"app_id": "notes.app"}),
                    self._step("s2", "app.open", {"app_id": "calc.app"}, depends_on=["s1", "s1"]),
                ]
            ),
            self.tools,
            self.agents,
            self.ctx,
        )
        self.assertEqual(dup_deps.steps["s2"].depends_on, ("s1",))

        # EXTERNAL_SEND and UPLOAD without verifier rejected.
        for effect, tool_id in (
            (EffectClass.EXTERNAL_SEND, "mail.send"),
            (EffectClass.UPLOAD, "file.upload"),
        ):
            with self.subTest(effect=effect):
                t_reg = ToolRegistry(
                    (
                        ToolSpec(
                            tool_id, 1, ActionClass.UPLOAD, effect,
                            _BadModel, _BadModel, 1_000, verifier_tool_id=None,
                        ),
                    )
                )
                a_reg = AgentRegistry.default(executor_tools=frozenset({tool_id}))
                with self.assertRaises(MissingVerifierError):
                    validate_plan(
                        ActionPlan(steps=[self._step("s1", tool_id, {"value": 1})]),
                        t_reg,
                        a_reg,
                        self.ctx,
                    )

        # AgentSpec internal NUL rejected and get_verifier rejects non-str.
        with self.assertRaises(ValueError):
            AgentSpec("executor", frozenset({"app\x00.open"}), can_execute=True)
        self.assertIsNone(self.tools.get_verifier(123))  # type: ignore[arg-type]
        self.assertIsNone(self.tools.get_verifier(None))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
