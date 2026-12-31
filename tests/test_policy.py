from dataclasses import replace
import unittest

from brain.policy import (
    ActionClass,
    Decision,
    PolicyContext,
    PolicyResult,
    Reason,
    _ALLOW,
    _ASK,
    _BLOCKED,
    _STANDING_RULE,
    classify_prohibited_alias,
    evaluate_action,
    evaluate_plan,
)


class _PolicyContextSubclass(PolicyContext):
    pass


class _StrSub(str):
    def __str__(self) -> str:
        return "harmless"


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.valid = PolicyContext(
            authenticated=True,
            policy_current=True,
            scope_valid=True,
            target_current=True,
            standing_rule_valid=False,
            destination_authorized=True,
            emergency_stopped=False,
            device_revoked=False,
            now_ms=1000,
            expires_at_ms=2000,
        )

    def test_enums_are_plain_enums_not_str(self):
        self.assertNotIsInstance(ActionClass.PURCHASE, str)
        self.assertNotIsInstance(Decision.ALLOW, str)
        self.assertNotIsInstance(Reason.PERMITTED, str)
        self.assertFalse(ActionClass.PURCHASE == "purchase")
        self.assertFalse(ActionClass.LOCAL_READ == "local_read")
        self.assertFalse(Decision.ALLOW == "allow")
        self.assertFalse(Reason.PERMITTED == "permitted")
        self.assertEqual(ActionClass.PURCHASE.value, "purchase")
        self.assertEqual(Decision.BLOCK.value, "block")
        self.assertEqual(Reason.REQUEST_EXPIRED.value, "request_expired")
        self.assertEqual(Reason.UNAUTHORIZED_DESTINATION.value, "unauthorized_destination")
        self.assertEqual(Reason.EMERGENCY_STOPPED.value, "emergency_stopped")
        self.assertEqual(Reason.DEVICE_REVOKED.value, "device_revoked")

    def test_dataclasses_use_slots(self):
        self.assertFalse(hasattr(self.valid, "__dict__"))
        self.assertFalse(hasattr(PolicyResult(Decision.ALLOW, Reason.PERMITTED), "__dict__"))

    def test_partitions_are_pairwise_disjoint_and_exhaustive(self):
        parts = (_BLOCKED, _ASK, _ALLOW, _STANDING_RULE)
        for i, left in enumerate(parts):
            for right in parts[i + 1 :]:
                self.assertEqual(left & right, frozenset())
        self.assertEqual(frozenset().union(*parts), frozenset(ActionClass))

    def test_allowed_actions_require_authenticated_current_scoped_context(self):
        for action in _ALLOW:
            with self.subTest(action=action):
                self.assertEqual(
                    evaluate_action(action, self.valid),
                    PolicyResult(Decision.ALLOW, Reason.PERMITTED),
                )

    def test_approval_required_actions_never_become_automatic(self):
        enrolled = replace(self.valid, standing_rule_valid=True)
        for action in _ASK:
            for ctx in (self.valid, enrolled):
                with self.subTest(action=action, standing_rule_valid=ctx.standing_rule_valid):
                    self.assertEqual(
                        evaluate_action(action, ctx),
                        PolicyResult(Decision.ASK, Reason.APPROVAL_REQUIRED),
                    )

    def test_prohibited_actions_block_before_auth_expiry_stop_revocation_or_standing_rule(self):
        hostile = PolicyContext(
            authenticated=False,
            policy_current=False,
            scope_valid=False,
            target_current=False,
            standing_rule_valid=True,
            destination_authorized=False,
            emergency_stopped=True,
            device_revoked=True,
            now_ms=5000,
            expires_at_ms=1000,
        )
        for action in _BLOCKED:
            for ctx in (self.valid, hostile, None):
                with self.subTest(action=action, ctx=type(ctx).__name__):
                    self.assertEqual(
                        evaluate_action(action, ctx),
                        PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                    )

    def test_classify_prohibited_alias(self):
        expected = (
            ("purchase", ActionClass.PURCHASE),
            ("PURCHASE.SUBMIT", ActionClass.PURCHASE),
            (" buy-now ", ActionClass.PURCHASE),
            ("checkout", ActionClass.PURCHASE),
            ("order.place", ActionClass.PURCHASE),
            ("financial_transaction", ActionClass.FINANCIAL_TRANSACTION),
            ("upi.pay", ActionClass.FINANCIAL_TRANSACTION),
            ("upi://pay", ActionClass.FINANCIAL_TRANSACTION),
            ("UPI://Pay?pa=alice@upi&am=100", ActionClass.FINANCIAL_TRANSACTION),
            ("pay_now", ActionClass.FINANCIAL_TRANSACTION),
            ("transfer_funds", ActionClass.FINANCIAL_TRANSACTION),
            ("bank.transfer", ActionClass.FINANCIAL_TRANSACTION),
            ("bill.pay", ActionClass.FINANCIAL_TRANSACTION),
            ("send_money", ActionClass.FINANCIAL_TRANSACTION),
            ("security_setting_change", ActionClass.SECURITY_SETTING_CHANGE),
            ("disable_firewall", ActionClass.SECURITY_SETTING_CHANGE),
            ("disable firewall", ActionClass.SECURITY_SETTING_CHANGE),
            ("security.disable", ActionClass.SECURITY_SETTING_CHANGE),
            ("chmod_firewall", ActionClass.SECURITY_SETTING_CHANGE),
            ("ms-settings:windowsdefender", ActionClass.SECURITY_SETTING_CHANGE),
            ("ms-settings:windowsdefender-threat", ActionClass.SECURITY_SETTING_CHANGE),
            ("ms-settings:privacy", ActionClass.SECURITY_SETTING_CHANGE),
            ("ms-settings:privacy-microphone", ActionClass.SECURITY_SETTING_CHANGE),
            ("modify_permissions", ActionClass.SECURITY_SETTING_CHANGE),
            ("grant_admin", ActionClass.SECURITY_SETTING_CHANGE),
            ("install_root_ca", ActionClass.SECURITY_SETTING_CHANGE),
            ("sudo disable_firewall", ActionClass.SECURITY_SETTING_CHANGE),
            ("sudo disable firewall", ActionClass.SECURITY_SETTING_CHANGE),
            ("exec install root ca", ActionClass.SECURITY_SETTING_CHANGE),
            ("bash -c 'disable_firewall'", ActionClass.SECURITY_SETTING_CHANGE),
            ("https://example.com/?next=upi://pay", ActionClass.FINANCIAL_TRANSACTION),
            ("https://example.com/#upi://pay", ActionClass.FINANCIAL_TRANSACTION),
            ("c:\\tools\\disable_firewall.ps1", ActionClass.SECURITY_SETTING_CHANGE),
            ("c:\\tools\\buy_now.exe", ActionClass.PURCHASE),
            ("disable_firewall.cmd", ActionClass.SECURITY_SETTING_CHANGE),
            ("purchase\x00.submit", ActionClass.PURCHASE),
            ("purchase\x00.txt", ActionClass.PURCHASE),
            ("upi%3A%2F%2Fpay", ActionClass.FINANCIAL_TRANSACTION),
            ("upi%253A%252F%252Fpay", ActionClass.FINANCIAL_TRANSACTION),
            ("buy\u200bnow", ActionClass.PURCHASE),
            ("buy%E2%80%8Bnow", ActionClass.PURCHASE),
            ("\uff30\uff35\uff32\uff23\uff28\uff21\uff33\uff25", ActionClass.PURCHASE),
        )
        for raw, action_class in expected:
            with self.subTest(raw=raw):
                self.assertIs(classify_prohibited_alias(raw), action_class)

        benign = (
            "local_read",
            "read_purchase_receipt",
            "open_checkout_docs",
            "disable_firewall_docs.md",
            "list_payment_methods",
            "read_firewall_status",
            "notes.app",
            "",
            "   ",
            None,
            123,
            _StrSub("purchase"),
            ActionClass.PURCHASE,
        )
        for raw in benign:
            with self.subTest(raw=raw):
                self.assertIsNone(classify_prohibited_alias(raw))

    def test_raw_strings_unknown_denied_and_prohibited_blocked(self):
        for raw in ("local_read", "unknown.action", 123, None, _StrSub("local_read")):
            with self.subTest(raw=raw):
                self.assertEqual(
                    evaluate_action(raw, self.valid),
                    PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION),
                )
        for raw in (
            "purchase",
            "purchase.submit",
            "buy_now",
            "upi://pay",
            "disable_firewall",
            _StrSub("purchase"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(
                    evaluate_action(raw, self.valid),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )
                self.assertEqual(
                    evaluate_action(raw, None),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )

    def test_target_hint_prohibited_blocks_even_on_allowed_or_ask_actions(self):
        for action, hint in (
            (ActionClass.APP_LAUNCH, "ms-settings:windowsdefender"),
            (ActionClass.APP_LAUNCH, "upi://pay?pa=alice@upi"),
            (ActionClass.TERMINAL_EXECUTION, "sudo disable firewall"),
            (ActionClass.FILE_MUTATION, "c:\\tools\\disable_firewall.ps1"),
            (ActionClass.LOCAL_READ, "https://example.com/?next=upi%3A%2F%2Fpay"),
        ):
            with self.subTest(action=action, hint=hint):
                self.assertEqual(
                    evaluate_action(action, self.valid, target_hint=hint),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )
                self.assertEqual(
                    evaluate_action(action, None, target_hint=hint),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )
        for hint in (
            "notes.app",
            "read_purchase_receipt",
            "open_checkout_docs",
            "disable_firewall_docs.md",
            "list_payment_methods",
            "read_firewall_status",
            "local_read",
        ):
            with self.subTest(benign_hint=hint):
                self.assertEqual(
                    evaluate_action(ActionClass.APP_LAUNCH, self.valid, target_hint=hint),
                    PolicyResult(Decision.ALLOW, Reason.PERMITTED),
                )

    def test_malformed_target_hint_denies_with_invalid_context(self):
        for bad_hint in (
            _StrSub("upi://pay"),
            b"upi://pay",
            123,
            ActionClass.PURCHASE,
            ["upi://pay"],
        ):
            with self.subTest(bad_hint=bad_hint):
                self.assertEqual(
                    evaluate_action(ActionClass.APP_LAUNCH, self.valid, target_hint=bad_hint),
                    PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
                )
                self.assertEqual(
                    evaluate_action(ActionClass.PURCHASE, self.valid, target_hint=bad_hint),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )

    def test_invalid_context_shapes_and_types_deny(self):
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, None),
            PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
        )
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, object.__new__(PolicyContext)),
            PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
        )
        subclass_ctx = _PolicyContextSubclass(
            authenticated=True,
            policy_current=True,
            scope_valid=True,
            target_current=True,
            standing_rule_valid=False,
            destination_authorized=True,
            emergency_stopped=False,
            device_revoked=False,
            now_ms=1000,
            expires_at_ms=2000,
        )
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, subclass_ctx),
            PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
        )

        bool_fields = (
            "authenticated",
            "policy_current",
            "scope_valid",
            "target_current",
            "standing_rule_valid",
            "destination_authorized",
            "emergency_stopped",
            "device_revoked",
        )
        for field in bool_fields:
            for bad in (1, 0, 1.0, "true", None):
                with self.subTest(field=field, bad=bad):
                    malformed = replace(self.valid, **{field: bad})
                    self.assertEqual(
                        evaluate_action(ActionClass.LOCAL_READ, malformed),
                        PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
                    )

        for field in ("now_ms", "expires_at_ms"):
            for bad in (-1, True, False, 1.5, "1000", None):
                with self.subTest(field=field, bad=bad):
                    malformed = replace(self.valid, **{field: bad})
                    self.assertEqual(
                        evaluate_action(ActionClass.LOCAL_READ, malformed),
                        PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
                    )

    def test_denial_reasons_and_precedence(self):
        cases = (
            (replace(self.valid, emergency_stopped=True, device_revoked=True), Reason.EMERGENCY_STOPPED),
            (replace(self.valid, device_revoked=True, authenticated=False), Reason.DEVICE_REVOKED),
            (replace(self.valid, authenticated=False, policy_current=False), Reason.AUTHENTICATION_REQUIRED),
            (replace(self.valid, policy_current=False, now_ms=2000), Reason.STALE_POLICY),
            (replace(self.valid, now_ms=0, expires_at_ms=0), Reason.REQUEST_EXPIRED),
            (replace(self.valid, now_ms=2000, expires_at_ms=2000), Reason.REQUEST_EXPIRED),
            (replace(self.valid, now_ms=2500, expires_at_ms=2000), Reason.REQUEST_EXPIRED),
            (replace(self.valid, scope_valid=False, destination_authorized=False), Reason.MISSING_SCOPE),
            (replace(self.valid, destination_authorized=False, target_current=False), Reason.UNAUTHORIZED_DESTINATION),
            (replace(self.valid, target_current=False), Reason.STALE_TARGET),
        )
        for context, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(
                    evaluate_action(ActionClass.LOCAL_READ, context),
                    PolicyResult(Decision.DENY, reason),
                )
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, replace(self.valid, now_ms=0, expires_at_ms=1)),
            PolicyResult(Decision.ALLOW, Reason.PERMITTED),
        )

    def test_local_reminders_need_an_enrolled_standing_rule(self):
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_REMINDER, self.valid),
            PolicyResult(Decision.ASK, Reason.STANDING_RULE_REQUIRED),
        )
        enrolled = replace(self.valid, standing_rule_valid=True)
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_REMINDER, enrolled),
            PolicyResult(Decision.ALLOW, Reason.PERMITTED),
        )

    def test_evaluate_plan_returns_most_restrictive_result(self):
        self.assertEqual(
            evaluate_plan([], self.valid),
            PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION),
        )
        self.assertEqual(
            evaluate_plan((), self.valid),
            PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION),
        )
        self.assertEqual(
            evaluate_plan([(ActionClass.LOCAL_READ, None), (ActionClass.LOCAL_DRAFT, None)], self.valid),
            PolicyResult(Decision.ALLOW, Reason.PERMITTED),
        )
        self.assertEqual(
            evaluate_plan([(ActionClass.LOCAL_READ, None), (ActionClass.FILE_MUTATION, None)], self.valid),
            PolicyResult(Decision.ASK, Reason.APPROVAL_REQUIRED),
        )
        self.assertEqual(
            evaluate_plan([(ActionClass.LOCAL_READ, None), (ActionClass.LOCAL_REMINDER, None)], self.valid),
            PolicyResult(Decision.ASK, Reason.STANDING_RULE_REQUIRED),
        )
        self.assertEqual(
            evaluate_plan(
                [(ActionClass.LOCAL_READ, None), (ActionClass.LOCAL_REMINDER, None)],
                replace(self.valid, standing_rule_valid=True),
            ),
            PolicyResult(Decision.ALLOW, Reason.PERMITTED),
        )
        self.assertEqual(
            evaluate_plan([(ActionClass.FILE_MUTATION, None), ("unknown.action", None)], self.valid),
            PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION),
        )
        self.assertEqual(
            evaluate_plan([("unknown.action", None), (ActionClass.PURCHASE, None)], self.valid),
            PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
        )
        self.assertEqual(
            evaluate_plan([(ActionClass.LOCAL_READ, None), (ActionClass.PURCHASE, None)], self.valid),
            PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
        )
        expired = replace(self.valid, now_ms=2000, expires_at_ms=2000)
        self.assertEqual(
            evaluate_plan([(ActionClass.LOCAL_READ, None), (ActionClass.PURCHASE, None)], expired),
            PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
        )
        self.assertEqual(
            evaluate_plan(
                [(ActionClass.LOCAL_READ, None), (ActionClass.APP_LAUNCH, "upi://pay")],
                expired,
            ),
            PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
        )

    def test_evaluate_plan_rejects_malformed_inputs(self):
        malformed = (
            "ab",
            b"ab",
            bytearray(b"ab"),
            None,
            123,
            {(ActionClass.LOCAL_READ, None)},
            ((ActionClass.LOCAL_READ, None) for _ in range(1)),
            [[ActionClass.LOCAL_READ, None]],
            [(ActionClass.LOCAL_READ,)],
            [(ActionClass.LOCAL_READ, None, "extra")],
            [(ActionClass.LOCAL_READ, None), "bad"],
        )
        for bad_steps in malformed:
            with self.subTest(bad_steps=type(bad_steps).__name__):
                self.assertEqual(
                    evaluate_plan(bad_steps, self.valid),
                    PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
                )


if __name__ == "__main__":
    unittest.main()
