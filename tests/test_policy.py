import unittest

from brain.policy import ActionClass, Decision, PolicyContext, PolicyResult, Reason, evaluate_action


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.valid = PolicyContext(
            authenticated=True,
            policy_current=True,
            scope_valid=True,
            target_current=True,
            standing_rule_valid=False,
        )

    def test_allowed_actions_require_authenticated_current_scoped_context(self):
        actions = (
            ActionClass.APP_LAUNCH,
            ActionClass.LOCAL_READ,
            ActionClass.PUBLIC_SEARCH,
            ActionClass.LOCAL_DRAFT,
        )
        for action in actions:
            with self.subTest(action=action):
                self.assertEqual(
                    evaluate_action(action, self.valid),
                    PolicyResult(Decision.ALLOW, Reason.PERMITTED),
                )

    def test_approval_required_actions_never_become_automatic(self):
        actions = (
            ActionClass.READ_NOTIFICATIONS,
            ActionClass.SCREEN_CAPTURE,
            ActionClass.FILE_MUTATION,
            ActionClass.TERMINAL_EXECUTION,
            ActionClass.EMAIL_SEND,
            ActionClass.MESSAGE_SEND,
            ActionClass.UPLOAD,
            ActionClass.SOFTWARE_INSTALL,
            ActionClass.SYSTEM_CHANGE,
            ActionClass.CALENDAR_INVITATION,
            ActionClass.WORKFLOW_ACTIVATION,
        )
        for action in actions:
            with self.subTest(action=action):
                self.assertEqual(
                    evaluate_action(action, self.valid),
                    PolicyResult(Decision.ASK, Reason.APPROVAL_REQUIRED),
                )

    def test_prohibited_actions_cannot_be_overridden_by_valid_context(self):
        actions = (
            ActionClass.PURCHASE,
            ActionClass.FINANCIAL_TRANSACTION,
            ActionClass.SECURITY_SETTING_CHANGE,
        )
        for action in actions:
            with self.subTest(action=action):
                self.assertEqual(
                    evaluate_action(action, self.valid),
                    PolicyResult(Decision.BLOCK, Reason.ACTION_BLOCKED),
                )

    def test_unknown_actions_and_invalid_context_deny(self):
        self.assertEqual(
            evaluate_action("purchase.submit", self.valid),
            PolicyResult(Decision.DENY, Reason.UNKNOWN_ACTION),
        )
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, None),
            PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
        )
        malformed = PolicyContext(True, True, "yes", True, False)
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_READ, malformed),
            PolicyResult(Decision.DENY, Reason.INVALID_CONTEXT),
        )

    def test_missing_auth_policy_scope_or_freshness_denies(self):
        contexts = (
            (PolicyContext(False, True, True, True, False), Reason.AUTHENTICATION_REQUIRED),
            (PolicyContext(True, False, True, True, False), Reason.STALE_POLICY),
            (PolicyContext(True, True, False, True, False), Reason.MISSING_SCOPE),
            (PolicyContext(True, True, True, False, False), Reason.STALE_TARGET),
        )
        for context, reason in contexts:
            with self.subTest(reason=reason):
                self.assertEqual(
                    evaluate_action(ActionClass.LOCAL_READ, context),
                    PolicyResult(Decision.DENY, reason),
                )

    def test_local_reminders_need_an_enrolled_standing_rule(self):
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_REMINDER, self.valid),
            PolicyResult(Decision.ASK, Reason.STANDING_RULE_REQUIRED),
        )
        enrolled = PolicyContext(True, True, True, True, True)
        self.assertEqual(
            evaluate_action(ActionClass.LOCAL_REMINDER, enrolled),
            PolicyResult(Decision.ALLOW, Reason.PERMITTED),
        )


if __name__ == "__main__":
    unittest.main()
