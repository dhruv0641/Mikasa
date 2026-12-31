from datetime import datetime, timezone
from decimal import Decimal
import unittest
from zoneinfo import ZoneInfo

from brain.policy import Decision, PolicyContext
from brain.tools_local import (
    FinanceEntry,
    ProactiveCandidate,
    ProactiveSuggester,
    QuizQuestion,
    ScheduleBlock,
    WorkflowStepDraft,
    analyze_csv_column,
    extract_workflow_draft,
    grade_quiz,
    plan_day_schedule,
    summarize_finance_entries,
)


def _valid_ctx(*, standing_rule: bool = False) -> PolicyContext:
    return PolicyContext(
        authenticated=True,
        policy_current=True,
        scope_valid=True,
        target_current=True,
        standing_rule_valid=standing_rule,
        destination_authorized=True,
        emergency_stopped=False,
        device_revoked=False,
        now_ms=1000,
        expires_at_ms=5000,
    )


class LocalToolsTests(unittest.TestCase):
    def test_f28_csv_analysis_reconciles_row_counts_and_groups(self):
        csv_text = "cat,amount\nfood,120.50\ntravel,80.25\nfood,\ntravel,19.75\n"
        res = analyze_csv_column(csv_text, "amount", group_column="cat")
        self.assertTrue(res.reconciled)
        self.assertEqual((res.input_rows, res.valid_rows, res.skipped_rows), (4, 3, 1))
        self.assertEqual(res.total, Decimal("220.50"))
        self.assertEqual(res.minimum, Decimal("19.75"))
        self.assertEqual(res.maximum, Decimal("120.50"))
        self.assertEqual(dict(res.by_group), {"food": Decimal("120.50"), "travel": Decimal("100.00")})

        with self.assertRaises(ValueError):
            analyze_csv_column("cat,amount\nfood,NaN\n", "amount")
        with self.assertRaises(ValueError):
            analyze_csv_column("cat,amount\nfood,1\n", "missing")

    def test_f31_finance_summary_reconciles_and_rejects_duplicates(self):
        entries = (
            FinanceEntry("e1", "salary", 500000, "income"),
            FinanceEntry("e2", "food", 25000, "expense"),
            FinanceEntry("e3", "food", 15000, "expense"),
            FinanceEntry("e4", "books", 10000, "expense"),
        )
        summary = summarize_finance_entries(entries)
        self.assertTrue(summary.reconciled)
        self.assertEqual(summary.entry_count, 4)
        self.assertEqual(summary.income_paise, 500000)
        self.assertEqual(summary.expense_paise, 50000)
        self.assertEqual(summary.net_paise, 450000)
        self.assertEqual(dict(summary.expense_by_category_paise), {"books": 10000, "food": 40000})

        with self.assertRaises(ValueError):
            summarize_finance_entries((entries[0], entries[0]))
        with self.assertRaises(ValueError):
            FinanceEntry("bad", "x", -1, "expense")

    def test_f32_day_plan_flags_overlaps_and_orders_chronologically(self):
        blocks = (
            ScheduleBlock("b3", "Lunch", 1200, 1300),
            ScheduleBlock("b1", "Deep work", 900, 1100),
            ScheduleBlock("b2", "Standup", 1000, 1030),
        )
        plan = plan_day_schedule(blocks)
        self.assertEqual([b.block_id for b in plan.ordered_blocks], ["b1", "b2", "b3"])
        self.assertTrue(plan.has_conflicts)
        self.assertEqual(plan.overlaps, (("b1", "b2"),))

        clean = plan_day_schedule((ScheduleBlock("a", "A", 100, 200), ScheduleBlock("b", "B", 200, 300)))
        self.assertFalse(clean.has_conflicts)

    def test_f33_quiz_grading_deterministic(self):
        qs = (
            QuizQuestion("q1", "Capital of Gujarat?", "Gandhinagar"),
            QuizQuestion("q2", "2 + 2?", "4"),
        )
        res = grade_quiz("GK", qs, {"q1": "  gandhinagar ", "q2": "5"})
        self.assertEqual((res.correct, res.total), (1, 2))
        self.assertAlmostEqual(res.score, 0.5)
        self.assertEqual(res.missed_ids, ("q2",))

    def test_f34_workflow_draft_inactive_and_blocks_prohibited(self):
        draft = extract_workflow_draft(
            "wf-notes",
            1,
            (
                WorkflowStepDraft("s1", "file.read"),
                WorkflowStepDraft("s2", "message.draft"),
            ),
            _valid_ctx(),
        )
        self.assertFalse(draft.active)
        self.assertTrue(draft.requires_preview_confirmation)
        self.assertEqual(draft.policy_decision, Decision.ALLOW)

        with self.assertRaises(PermissionError):
            extract_workflow_draft(
                "wf-bad",
                1,
                (WorkflowStepDraft("s1", "app.open", target_hint="upi://pay"),),
                _valid_ctx(),
            )
        with self.assertRaises(PermissionError):
            extract_workflow_draft(
                "wf-unk",
                1,
                (WorkflowStepDraft("s1", "purchase.submit"),),
                _valid_ctx(),
            )

    def test_f24_proactive_quiet_hours_dedup_and_dismiss(self):
        ist = ZoneInfo("Asia/Kolkata")
        quiet_ms = int(datetime(2026, 12, 31, 23, 30, tzinfo=ist).timestamp() * 1000)
        day_ms = int(datetime(2026, 12, 31, 10, 0, tzinfo=ist).timestamp() * 1000)
        future_ms = day_ms + 60_000

        suggester = ProactiveSuggester(timezone="Asia/Kolkata", quiet_start_hour=22, quiet_end_hour=7)
        c1 = ProactiveCandidate("p1", "occ-1", "Stretch", day_ms - 1000)
        c2 = ProactiveCandidate("p2", "occ-2", "Water", day_ms - 500)
        c3 = ProactiveCandidate("p3", "occ-3", "Later", future_ms)

        self.assertEqual(suggester.select_due((c1, c2, c3), now_ms=quiet_ms), ())
        suggester.dismiss("occ-2")
        self.assertEqual(suggester.select_due((c1, c2, c3), now_ms=day_ms), (c1,))
        # Once-per-occurrence dedup prevents repeat firing
        self.assertEqual(suggester.select_due((c1, c2, c3), now_ms=day_ms), ())
        # Sanity check UTC conversion invariance
        self.assertEqual(int(datetime.fromtimestamp(day_ms / 1000, tz=timezone.utc).timestamp() * 1000), day_ms)


if __name__ == "__main__":
    unittest.main()
