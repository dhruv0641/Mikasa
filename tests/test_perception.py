import ast
from pathlib import Path
import unittest

from brain.perception import (
    BoundingBox,
    ExclusionReason,
    ExcludedAppGuard,
    FakePerceptionAdapter,
    GroundedElement,
    GroundingStatus,
    InvalidSpeechTransition,
    MAX_VOLATILE_FRAMES,
    NotificationDeduplicator,
    NotificationDropReason,
    NotificationEvent,
    ScreenSnapshot,
    SpeechState,
    SpeechTrigger,
    SpeechTurnState,
    TextRegion,
    VolatileFrameBuffer,
    validate_action_target,
)

ROOT = Path(__file__).resolve().parents[1]


class PerceptionContractTests(unittest.TestCase):
    def test_ast_isolation_no_disk_network_or_subprocess_imports(self):
        source = (ROOT / "brain" / "perception.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        forbidden = {
            "os",
            "pathlib",
            "shutil",
            "tempfile",
            "sqlite3",
            "socket",
            "urllib",
            "http",
            "requests",
            "httpx",
            "subprocess",
            "ctypes",
            "winreg",
        }
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        self.assertEqual(imported & forbidden, set())

        calls = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                calls.add(node.func.id)
        self.assertEqual(calls & {"open", "exec", "eval", "__import__"}, set())

    def test_excluded_app_guard_blocks_sensitive_apps_and_flags(self):
        guard = ExcludedAppGuard(extra_excluded_apps=("com.example.secret",))
        cases = (
            ("com.hdfc.netbanking", {}, ExclusionReason.BANKING),
            ("com.phonepe.app", {}, ExclusionReason.BANKING),
            ("com.google.android.apps.authenticator2", {}, ExclusionReason.AUTHENTICATOR),
            ("com.x8bit.bitwarden", {}, ExclusionReason.PASSWORD_MANAGER),
            ("com.example.otp.helper", {}, ExclusionReason.OTP),
            ("com.android.settings.password", {}, ExclusionReason.SECURE_SURFACE),
            ("com.android.managedprovisioning", {}, ExclusionReason.WORK_PROFILE),
            ("com.example.secret", {}, ExclusionReason.UNKNOWN_SENSITIVE),
            ("com.notes.app", {"flag_secure": True}, ExclusionReason.SECURE_SURFACE),
            ("com.notes.app", {"is_work_profile": True}, ExclusionReason.WORK_PROFILE),
            ("", {}, ExclusionReason.UNKNOWN_SENSITIVE),
            ("com.notes.app\x00", {}, ExclusionReason.UNKNOWN_SENSITIVE),
            ("com.notes.app", {"flag_secure": 1}, ExclusionReason.UNKNOWN_SENSITIVE),
        )
        for app_id, kwargs, reason in cases:
            with self.subTest(app_id=app_id, kwargs=kwargs):
                res = guard.check_app(app_id, **kwargs)
                self.assertTrue(res.excluded)
                self.assertEqual(res.reason, reason)

        ok = guard.check_app("com.notes.app")
        self.assertFalse(ok.excluded)
        self.assertEqual(ok.reason, ExclusionReason.NONE)

        # Invisible Cf format chars must NOT bypass app exclusion.
        zwsp_bank = guard.check_app("com.phone\u200bpe.app")
        self.assertTrue(zwsp_bank.excluded)
        self.assertEqual(zwsp_bank.reason, ExclusionReason.BANKING)

        # Unknown sensitivity flag fails closed.
        unk = guard.check_app("com.notes.app", is_unknown_sensitive=True)
        self.assertTrue(unk.excluded)
        self.assertEqual(unk.reason, ExclusionReason.UNKNOWN_SENSITIVE)

        # Optional allowlist mode blocks unlisted apps fail-closed.
        strict_guard = ExcludedAppGuard(allowed_apps=("com.notes.app",))
        self.assertFalse(strict_guard.check_app("com.notes.app").excluded)
        other = strict_guard.check_app("com.unlisted.app")
        self.assertTrue(other.excluded)
        self.assertEqual(other.reason, ExclusionReason.UNKNOWN_SENSITIVE)

    def test_active_session_stops_and_wipes_buffer_on_lock_revoke_or_target_change(self):
        guard = ExcludedAppGuard()
        buf = VolatileFrameBuffer(max_frames=3, ttl_ms=2000)

        for label, kwargs, expected in (
            ("locked", {"device_locked": True}, ExclusionReason.DEVICE_LOCKED),
            ("revoked", {"session_revoked": True}, ExclusionReason.SESSION_REVOKED),
            ("target_change", {"app_id": "com.other.app"}, ExclusionReason.TARGET_CHANGED),
            ("sensitive", {"app_id": "com.sbi.yono"}, ExclusionReason.BANKING),
            ("flag_secure", {"flag_secure": True}, ExclusionReason.SECURE_SURFACE),
        ):
            with self.subTest(case=label):
                start = guard.start_session("s1", "com.notes.app")
                self.assertFalse(start.excluded)
                self.assertTrue(buf.push("s1", "com.notes.app", 1, 1000, b"frame-data", now_ms=1100))
                check_kwargs = {
                    "session_id": "s1",
                    "app_id": "com.notes.app",
                    "frame_buffer": buf,
                }
                check_kwargs.update(kwargs)
                stopped = guard.check_active_session(**check_kwargs)
                self.assertTrue(stopped.stopped)
                self.assertEqual(stopped.reason, expected)
                self.assertIsNone(guard.active_session_id)
                self.assertEqual(len(buf), 0)

    def test_volatile_frame_buffer_bounds_ttl_eviction_and_wipe(self):
        with self.assertRaises(ValueError):
            VolatileFrameBuffer(max_frames=MAX_VOLATILE_FRAMES + 1)
        with self.assertRaises(ValueError):
            VolatileFrameBuffer(max_frames=0)

        buf = VolatileFrameBuffer(max_frames=3, ttl_ms=2000, max_frame_bytes=16)
        self.assertFalse(buf.push("s1", "com.notes.app", 1, 1000, b"old", now_ms=3000))
        self.assertFalse(buf.push("s1", "com.notes.app", 1, 5000, b"future", now_ms=4000))
        with self.assertRaises(ValueError):
            buf.push("s1", "com.notes.app", 1, 1000, b"x" * 17, now_ms=1000)

        for rev in (1, 2, 3, 4):
            self.assertTrue(
                buf.push("s1", "com.notes.app", rev, 1000 + rev * 100, f"f{rev}".encode(), now_ms=1500)
            )
        self.assertEqual(len(buf), 3)
        self.assertEqual([m.revision for m in buf.list_metadata(1500)], [2, 3, 4])
        latest = buf.get_latest(1500)
        self.assertIsNotNone(latest)
        self.assertEqual(latest.data, b"f4")
        self.assertNotIn("f4", repr(latest))

        # TTL expiry prunes frame 2 (captured at 1200) once now_ms reaches 3200
        self.assertEqual([m.revision for m in buf.list_metadata(3200)], [3, 4])
        self.assertEqual(buf.clear(), 2)
        self.assertIsNone(buf.get_latest(3200))

    def test_grounding_validation_and_embedded_vs_ocr_distinction(self):
        box = BoundingBox(10, 20, 100, 60)
        el_high = GroundedElement("btn-save", "Save", box, 0.92, source="embedded")
        el_low = GroundedElement("btn-send", "Send", box, 0.55, source="ocr")
        snap = ScreenSnapshot(
            session_id="s1",
            app_id="com.notes.app",
            revision=7,
            captured_ms=1000,
            text_regions=(
                TextRegion("Header text", "embedded", bbox=box, page=1, confidence=1.0),
                TextRegion("Scanned note", "ocr", bbox=box, page=2, confidence=0.81),
            ),
            elements=(el_high, el_low),
        )
        self.assertEqual(len(snap.text_regions_by_source("embedded")), 1)
        self.assertEqual(len(snap.text_regions_by_source("ocr")), 1)
        self.assertEqual(snap.text_regions_by_source("ocr")[0].page, 2)

        ok = validate_action_target(snap, "btn-save", 7, now_ms=3000)
        self.assertTrue(ok.valid)
        self.assertEqual(ok.status, GroundingStatus.VALID)
        self.assertEqual(ok.element, el_high)

        stale = validate_action_target(snap, "btn-save", 6, now_ms=3000)
        self.assertFalse(stale.valid)
        self.assertEqual(stale.status, GroundingStatus.STALE_REVISION)

        expired = validate_action_target(snap, "btn-save", 7, now_ms=6001)
        self.assertFalse(expired.valid)
        self.assertEqual(expired.status, GroundingStatus.EXPIRED_SNAPSHOT)

        skewed = validate_action_target(snap, "btn-save", 7, now_ms=999)
        self.assertFalse(skewed.valid)
        self.assertEqual(skewed.status, GroundingStatus.EXPIRED_SNAPSHOT)

        low_conf = validate_action_target(snap, "btn-send", 7, now_ms=3000)
        self.assertFalse(low_conf.valid)
        self.assertTrue(low_conf.needs_clarification)
        self.assertEqual(low_conf.status, GroundingStatus.LOW_CONFIDENCE)

        missing = validate_action_target(snap, "btn-none", 7, now_ms=3000)
        self.assertFalse(missing.valid)
        self.assertTrue(missing.needs_clarification)
        self.assertEqual(missing.status, GroundingStatus.MISSING_ELEMENT)

        bank_snap = ScreenSnapshot("s1", "com.icici.imobile", 1, 1000, elements=(el_high,))
        excl = validate_action_target(bank_snap, "btn-save", 1, now_ms=1500)
        self.assertFalse(excl.valid)
        self.assertEqual(excl.status, GroundingStatus.EXCLUDED_APP)
        self.assertEqual(excl.exclusion_reason, ExclusionReason.BANKING)

    def test_notification_deduplicator_and_sensitive_drops(self):
        dedup = NotificationDeduplicator()

        ev1 = NotificationEvent("com.office.chat", "k1", 1, 1000, "Team", "Standup at 10")
        self.assertTrue(dedup.ingest(ev1).accepted)

        dup = dedup.ingest(ev1)
        self.assertFalse(dup.accepted)
        self.assertEqual(dup.reason, NotificationDropReason.DUPLICATE)

        ev2 = NotificationEvent("com.office.chat", "k1", 2, 2000, "Team", "Standup moved to 11")
        self.assertTrue(dedup.ingest(ev2).accepted)

        stale = dedup.ingest(NotificationEvent("com.office.chat", "k1", 1, 3000, "Team", "old"))
        self.assertFalse(stale.accepted)
        self.assertEqual(stale.reason, NotificationDropReason.STALE_REVISION)

        for title, body, expected_reason in (
            ("Alert", "Your OTP is 123456", ExclusionReason.OTP),
            ("AlertZWSP", "Your O\u200bTP is 123456", ExclusionReason.OTP),
            ("સુરક્ષા", "તમારો ઓટીપી 998877 છે", ExclusionReason.OTP),
            ("ગુજZWSP", "તમારો ઓ\u200bટીપી 998877 છે", ExclusionReason.OTP),
            ("ગુજપિન", "તમારો પિન 1234", ExclusionReason.OTP),
            ("हिन्दीपासवर्ड", "आपका पासवर्ड रीसेट", ExclusionReason.OTP),
            ("Bank", "Your A/C XX1234 debited Rs 500", ExclusionReason.BANKING),
            ("SpentINR", "You spent ₹ 250 today", ExclusionReason.BANKING),
            ("બેંક", "તમારું ખાતું અપડેટ થયું", ExclusionReason.BANKING),
            ("હિન્દીલેનદેન", "आपका लेनदेन सफल", ExclusionReason.BANKING),
        ):
            with self.subTest(title=title):
                res = dedup.ingest(NotificationEvent("com.sms.app", f"otp-{title}", 1, 4000, title, body))
                self.assertFalse(res.accepted)
                self.assertEqual(res.reason, NotificationDropReason.SENSITIVE_CONTENT)
                self.assertEqual(res.exclusion_reason, expected_reason)

        app_drop = dedup.ingest(NotificationEvent("com.paytm.app", "k2", 1, 4000, "Hi", "Note"))
        self.assertFalse(app_drop.accepted)
        self.assertEqual(app_drop.reason, NotificationDropReason.EXCLUDED_APP)
        self.assertNotIn("Standup", repr(ev1))

    def test_speech_turn_state_interruption_and_zero_voice_authority(self):
        turn = SpeechTurnState(locale="gu-IN")
        self.assertFalse(turn.VOICE_GRANTS_PRIVILEGED_AUTHORITY)
        self.assertFalse(turn.grants_privileged_authority)
        self.assertFalse(turn.can_grant_authority(speaker_match=True, wake_word_matched=True))

        with self.assertRaises(ValueError):
            SpeechTurnState(locale="xx-YY")

        self.assertEqual(turn.start_listening("gu-IN", SpeechTrigger.PUSH_TO_TALK, 100), SpeechState.LISTENING)
        self.assertEqual(turn.update_locale("mixed"), "mixed")
        self.assertEqual(turn.begin_transcribing(200), SpeechState.TRANSCRIBING)
        self.assertEqual(turn.begin_speaking(300), SpeechState.SPEAKING)
        self.assertEqual(turn.interrupt(350), SpeechState.INTERRUPTED)
        self.assertEqual(turn.trigger, SpeechTrigger.BARGE_IN)
        self.assertEqual(turn.finish_turn(400), SpeechState.IDLE)

        with self.assertRaises(InvalidSpeechTransition):
            turn.begin_speaking(500)
        with self.assertRaises(InvalidSpeechTransition):
            turn.start_listening("hi-IN", SpeechTrigger.WAKE_WORD, 300)

    def test_fake_perception_adapter_end_to_end(self):
        adapter = FakePerceptionAdapter()
        box = BoundingBox(0, 0, 50, 50)
        snap = ScreenSnapshot(
            session_id="sess-1",
            app_id="com.notes.app",
            revision=1,
            captured_ms=1000,
            elements=(GroundedElement("ok-btn", "OK", box, 0.95),),
        )
        self.assertFalse(adapter.start_screen_session("sess-1", "com.notes.app").excluded)
        self.assertFalse(adapter.push_synthetic_frame(snap, b"synthetic", now_ms=1200).stopped)
        self.assertTrue(adapter.validate_target("ok-btn", 1, now_ms=1500).valid)

        # Switching to a new allowed session must still clear old frame buffer and snapshot.
        self.assertFalse(adapter.start_screen_session("sess-2", "com.reader.app").excluded)
        self.assertEqual(len(adapter.frame_buffer), 0)
        self.assertIsNone(adapter.latest_snapshot)

        # Re-open sess-1 to verify stop_session wipes both buffer and speech state.
        self.assertFalse(adapter.start_screen_session("sess-1", "com.notes.app").excluded)
        self.assertFalse(adapter.push_synthetic_frame(snap, b"synthetic", now_ms=1550).stopped)
        self.assertTrue(adapter.validate_target("ok-btn", 1, now_ms=1560).valid)

        adapter.speech.start_listening("hi-IN", SpeechTrigger.WAKE_WORD, 1600)
        stopped = adapter.stop_session(ExclusionReason.MANUAL_STOP, now_ms=1700)
        self.assertTrue(stopped.stopped)
        self.assertEqual(len(adapter.frame_buffer), 0)
        self.assertEqual(adapter.speech.state, SpeechState.IDLE)
        self.assertFalse(adapter.validate_target("ok-btn", 1, now_ms=1700).valid)


if __name__ == "__main__":
    unittest.main()
