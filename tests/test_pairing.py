import hashlib
import hmac
import unittest

from brain.pairing import LocalPairingService, PairingError, require_owner_2fa_proof


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.svc = LocalPairingService(master_secret=b"m" * 32)
        self.dev_key = b"k" * 32
        self.now = 1_000_000

    def _sign(self, ch, dev_id):
        return hmac.new(
            self.dev_key,
            f"{ch.challenge_id}:{dev_id}:{ch.nonce_hex}".encode("ascii"),
            hashlib.sha256,
        ).hexdigest()

    def test_pairing_requires_2fa_valid_mac_single_use_and_expiry(self):
        ch = self.svc.issue_challenge("dev-phone", now_ms=self.now)
        sig = self._sign(ch, "dev-phone")

        with self.assertRaises(PairingError):
            self.svc.verify_pairing_and_issue_session(
                ch.challenge_id, "dev-phone", sig,
                device_key_material=self.dev_key,
                two_factor_verified=False,
                policy_version=1,
                now_ms=self.now + 100,
            )

        session, token = self.svc.verify_pairing_and_issue_session(
            ch.challenge_id, "dev-phone", sig,
            device_key_material=self.dev_key,
            two_factor_verified=True,
            policy_version=1,
            now_ms=self.now + 100,
        )
        # Single-use replay rejected.
        with self.assertRaises(PairingError):
            self.svc.verify_pairing_and_issue_session(
                ch.challenge_id, "dev-phone", sig,
                device_key_material=self.dev_key,
                two_factor_verified=True,
                policy_version=1,
                now_ms=self.now + 200,
            )

        # Valid session checks out; stale policy version or wrong token fails.
        ok = self.svc.validate_session(
            session.session_id, "dev-phone", token,
            expected_policy_version=1, now_ms=self.now + 500,
        )
        self.assertEqual(ok.device_id, "dev-phone")
        with self.assertRaises(PairingError):
            self.svc.validate_session(
                session.session_id, "dev-phone", token,
                expected_policy_version=2, now_ms=self.now + 500,
            )
        with self.assertRaises(PairingError):
            self.svc.validate_session(
                session.session_id, "dev-phone", "wrong-token",
                expected_policy_version=1, now_ms=self.now + 500,
            )
        # Expiry enforced.
        with self.assertRaises(PairingError):
            self.svc.validate_session(
                session.session_id, "dev-phone", token,
                expected_policy_version=1, now_ms=session.expires_ms,
            )

    def test_expired_challenge_and_device_revocation(self):
        ch_exp = self.svc.issue_challenge("dev-1", now_ms=self.now, ttl_ms=1000)
        with self.assertRaises(PairingError):
            self.svc.verify_pairing_and_issue_session(
                ch_exp.challenge_id, "dev-1", self._sign(ch_exp, "dev-1"),
                device_key_material=self.dev_key, two_factor_verified=True,
                policy_version=1, now_ms=self.now + 1000,
            )

        ch2 = self.svc.issue_challenge("dev-2", now_ms=self.now)
        sess, tok = self.svc.verify_pairing_and_issue_session(
            ch2.challenge_id, "dev-2", self._sign(ch2, "dev-2"),
            device_key_material=self.dev_key, two_factor_verified=True,
            policy_version=1, now_ms=self.now + 10,
        )
        self.assertEqual(self.svc.revoke_device("dev-2"), 1)
        with self.assertRaises(PairingError):
            self.svc.validate_session(
                sess.session_id, "dev-2", tok, expected_policy_version=1, now_ms=self.now + 20,
            )
        with self.assertRaises(PairingError):
            self.svc.issue_challenge("dev-2", now_ms=self.now + 30)

    def test_voice_never_satisfies_owner_2fa_proof(self):
        with self.assertRaises(PairingError):
            require_owner_2fa_proof(
                "resume_after_stop",
                {"method": "voice", "verified": True, "device_id": "dev-1", "expires_ms": 2000},
                expected_device_id="dev-1",
                now_ms=1000,
            )
        with self.assertRaises(PairingError):
            require_owner_2fa_proof(
                "resume_after_stop",
                {"method": "biometric", "verified": True, "device_id": "dev-other", "expires_ms": 2000},
                expected_device_id="dev-1",
                now_ms=1000,
            )
        require_owner_2fa_proof(
            "resume_after_stop",
            {"method": "biometric", "verified": True, "device_id": "dev-1", "action": "resume_after_stop", "expires_ms": 2000},
            expected_device_id="dev-1",
            now_ms=1000,
        )
        # Missing or mismatched action binding & single-use assertion_ref replay protection.
        with self.assertRaises(PairingError):
            require_owner_2fa_proof(
                "resume_after_stop",
                {"method": "biometric", "verified": True, "device_id": "dev-1", "expires_ms": 2000},
                expected_device_id="dev-1",
                now_ms=1000,
            )
        with self.assertRaises(PairingError):
            require_owner_2fa_proof(
                "resume_after_stop",
                {"method": "biometric", "verified": True, "device_id": "dev-1", "action": "other", "expires_ms": 2000},
                expected_device_id="dev-1",
                now_ms=1000,
            )
        with self.assertRaises(PairingError):
            require_owner_2fa_proof(
                "resume_after_stop",
                {"method": "biometric", "verified": True, "device_id": "dev-1", "action": "resume_after_stop", "expires_ms": 1_000_000},
                expected_device_id="dev-1",
                now_ms=1000,
            )
        used = set()
        proof = {"method": "totp", "verified": True, "device_id": "dev-1", "action": "resume_after_stop", "assertion_ref": "a-1", "expires_ms": 2000}
        require_owner_2fa_proof("resume_after_stop", proof, expected_device_id="dev-1", now_ms=1000, used_refs=used)
        with self.assertRaises(PairingError):
            require_owner_2fa_proof("resume_after_stop", proof, expected_device_id="dev-1", now_ms=1000, used_refs=used)

    def test_challenge_cap_and_clock_skew_rejection(self):
        for _ in range(8):
            ch = self.svc.issue_challenge("dev-cap", now_ms=self.now)
        with self.assertRaises(PairingError):
            self.svc.issue_challenge("dev-cap", now_ms=self.now)
        # Backward clock skew fails closed.
        with self.assertRaises(PairingError):
            self.svc.verify_pairing_and_issue_session(
                ch.challenge_id, "dev-cap", self._sign(ch, "dev-cap"),
                device_key_material=self.dev_key, two_factor_verified=True,
                policy_version=1, now_ms=self.now - 1,
            )


if __name__ == "__main__":
    unittest.main()
