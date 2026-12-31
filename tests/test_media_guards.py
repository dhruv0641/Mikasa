"""Unit tests for F26 CameraCaptureGuard and F27 ImageCreationPreview."""

import unittest

from brain.media_guards import (
    CameraCaptureGuard,
    CameraPolicyError,
    ImagePolicyError,
    MAX_CAMERA_FRAME_BYTES,
    build_image_preview,
    verify_image_save_approval,
)


class MediaGuardsTests(unittest.TestCase):
    def test_camera_requires_explicit_foreground_unlocked_local_gesture(self) -> None:
        guard = CameraCaptureGuard()
        permit = guard.authorize_capture(
            gesture_id="gest-1",
            explicit_user_gesture=True,
            device_locked=False,
            app_in_foreground=True,
            local_only=True,
            mime_type="image/jpeg",
            frame_bytes=1024,
            now_ms=1000,
        )
        self.assertTrue(permit.local_only)
        self.assertFalse(permit.persist_raw)
        self.assertEqual(permit.expires_ms, 31_000)

        # Replay of gesture_id blocked.
        with self.assertRaises(CameraPolicyError):
            guard.authorize_capture(
                gesture_id="gest-1",
                explicit_user_gesture=True,
                device_locked=False,
                app_in_foreground=True,
                local_only=True,
                mime_type="image/jpeg",
                frame_bytes=1024,
                now_ms=1000,
            )

        bad_cases = (
            {"gesture_id": "g2", "explicit_user_gesture": False},
            {"gesture_id": "g3", "device_locked": True},
            {"gesture_id": "g4", "app_in_foreground": False},
            {"gesture_id": "g5", "local_only": False},
            {"gesture_id": "g6", "mime_type": "video/mp4"},
            {"gesture_id": "g7", "frame_bytes": MAX_CAMERA_FRAME_BYTES + 1},
            {"gesture_id": "g8", "frame_bytes": 0},
            {"gesture_id": "g9", "ttl_ms": 60_000},
        )
        for overrides in bad_cases:
            kwargs = {
                "gesture_id": "gx",
                "explicit_user_gesture": True,
                "device_locked": False,
                "app_in_foreground": True,
                "local_only": True,
                "mime_type": "image/png",
                "frame_bytes": 512,
                "now_ms": 1000,
            }
            kwargs.update(overrides)
            with self.subTest(overrides=overrides):
                with self.assertRaises(CameraPolicyError):
                    guard.authorize_capture(**kwargs)

    def test_image_preview_cost_cap_and_save_approval(self) -> None:
        preview = build_image_preview(
            "Minimalist diagram of a local notebook",
            target_filename="notebook-diagram.png",
            estimated_cost_paise=0,
        )
        self.assertTrue(preview.requires_file_save_approval)
        self.assertFalse(preview.saved)

        # Paid generation disabled by default.
        with self.assertRaises(ImagePolicyError):
            build_image_preview("test", estimated_cost_paise=100)
        # Paid exceeding cap or hard 50,000-paise ceiling rejected.
        with self.assertRaises(ImagePolicyError):
            build_image_preview(
                "test",
                estimated_cost_paise=500,
                allow_paid_routes=True,
                monthly_budget_cap_paise=400,
            )
        with self.assertRaises(ImagePolicyError):
            build_image_preview(
                "test",
                estimated_cost_paise=100,
                allow_paid_routes=True,
                monthly_budget_cap_paise=50_001,
            )
        # Path traversal filename blocked.
        for bad_name in ("../evil.png", "sub/evil.png", "sub\\evil.png", "script.exe"):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ImagePolicyError):
                    build_image_preview("test", target_filename=bad_name)

        # Approval verification checks flag, expiry, and SHA-256 binding.
        self.assertTrue(
            verify_image_save_approval(
                preview,
                approval_ref="apr-img-1",
                approved_sha256=preview.content_sha256,
                approved_by_user=True,
                now_ms=1000,
                expires_at_ms=5000,
            )
        )
        with self.assertRaises(ImagePolicyError):
            verify_image_save_approval(
                preview,
                approval_ref="apr-img-1",
                approved_sha256=preview.content_sha256,
                approved_by_user=False,
                now_ms=1000,
                expires_at_ms=5000,
            )
        with self.assertRaises(ImagePolicyError):
            verify_image_save_approval(
                preview,
                approval_ref="apr-img-1",
                approved_sha256="0" * 64,
                approved_by_user=True,
                now_ms=1000,
                expires_at_ms=5000,
            )
        with self.assertRaises(ImagePolicyError):
            verify_image_save_approval(
                preview,
                approval_ref="apr-img-1",
                approved_sha256=preview.content_sha256,
                approved_by_user=True,
                now_ms=5000,
                expires_at_ms=5000,
            )


if __name__ == "__main__":
    unittest.main()
