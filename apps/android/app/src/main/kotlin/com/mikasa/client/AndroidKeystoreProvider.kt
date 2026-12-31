package com.mikasa.client

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.ProviderException
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * Public metadata for a device-bound signing key. Private key material never leaves Keystore.
 */
data class DeviceKeyInfo(
    val alias: String,
    val algorithm: String,
    val publicKeyDer: ByteArray,
    val sha256Fingerprint: String,
    val isStrongBoxBacked: Boolean,
    val userAuthenticationRequired: Boolean
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is DeviceKeyInfo) return false
        return alias == other.alias &&
            algorithm == other.algorithm &&
            publicKeyDer.contentEquals(other.publicKeyDer) &&
            sha256Fingerprint == other.sha256Fingerprint &&
            isStrongBoxBacked == other.isStrongBoxBacked &&
            userAuthenticationRequired == other.userAuthenticationRequired
    }

    override fun hashCode(): Int {
        var result = alias.hashCode()
        result = 31 * result + algorithm.hashCode()
        result = 31 * result + publicKeyDer.contentHashCode()
        result = 31 * result + sha256Fingerprint.hashCode()
        result = 31 * result + isStrongBoxBacked.hashCode()
        result = 31 * result + userAuthenticationRequired.hashCode()
        return result
    }
}

/**
 * Abstraction for device-bound ECDSA P-256 keypair management (pairing/challenge signing).
 * Private keys must remain non-exportable inside hardware-backed storage.
 */
interface DeviceKeyProvider {
    fun hasKey(): Boolean
    fun ensureKeyPair(requireUserAuthentication: Boolean = false): DeviceKeyInfo
    fun publicKeyDer(): ByteArray?
    fun signChallenge(bytes: ByteArray): ByteArray
    fun deleteKey()
}

/**
 * Pure-Kotlin SHA-256 public-key fingerprint helpers (JVM-testable without Android runtime).
 */
object DeviceKeyFingerprint {
    private val HEX_CHARS = "0123456789abcdef".toCharArray()
    private val SHA256_HEX_REGEX = Regex("^[0-9a-f]{64}$")

    fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        val out = CharArray(digest.size * 2)
        for (i in digest.indices) {
            val v = digest[i].toInt() and 0xFF
            out[i * 2] = HEX_CHARS[v ushr 4]
            out[i * 2 + 1] = HEX_CHARS[v and 0x0F]
        }
        return String(out)
    }

    fun fingerprintOfPublicKey(publicKeyDer: ByteArray): String {
        require(publicKeyDer.isNotEmpty()) { "publicKeyDer must not be empty" }
        return sha256Hex(publicKeyDer)
    }

    /**
     * Formats the leading [hexChars] of a lowercase 64-char SHA-256 hex digest as
     * colon-separated 4-char groups (e.g. `ab12:cd34:ef56:7890`).
     */
    fun formatPrefix(sha256Hex: String, hexChars: Int = 16): String {
        val normalized = sha256Hex.trim().lowercase()
        require(SHA256_HEX_REGEX.matches(normalized)) { "Expected 64-char SHA-256 hex digest" }
        require(hexChars in 4..64 && hexChars % 4 == 0) { "hexChars must be a multiple of 4 in 4..64" }
        return normalized.take(hexChars).chunked(4).joinToString(":")
    }
}

/**
 * Real AndroidKeyStore ECDSA P-256 device keypair manager.
 *
 * Attempts StrongBox generation first and silently falls back to TEE when StrongBox is
 * unavailable on the device. Setting [requireUserAuthentication] gates signing behind
 * device biometric/credential authentication.
 *
 * Canonical requirements: reference/kit/MIKASA.md §15.
 */
class AndroidKeystoreProvider(
    private val keyAlias: String = DEFAULT_KEY_ALIAS
) : DeviceKeyProvider {
    init {
        require(keyAlias.isNotBlank()) { "keyAlias must not be blank" }
    }

    private fun loadKeyStore(): KeyStore =
        KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }

    override fun hasKey(): Boolean = loadKeyStore().containsAlias(keyAlias)

    override fun ensureKeyPair(requireUserAuthentication: Boolean): DeviceKeyInfo {
        val keyStore = loadKeyStore()
        var strongBoxFromGeneration: Boolean? = null
        if (!keyStore.containsAlias(keyAlias)) {
            strongBoxFromGeneration = generateKeyPairWithFallback(requireUserAuthentication)
        }
        val refreshed = loadKeyStore()
        val entry = refreshed.getEntry(keyAlias, null) as? KeyStore.PrivateKeyEntry
            ?: throw IllegalStateException("Keystore entry missing or not a PrivateKeyEntry: $keyAlias")
        val pubDer = entry.certificate.publicKey.encoded
            ?: throw IllegalStateException("Public key encoding unavailable for alias: $keyAlias")
        val keyInfo = readKeyInfo(entry.privateKey)
        val isStrongBox = strongBoxFromGeneration ?: isStrongBoxFromKeyInfo(keyInfo)
        val keyAlreadyExisted = strongBoxFromGeneration == null
        // Fail closed if an existing key's auth binding cannot be verified when caller requires auth.
        val authRequired = keyInfo?.isUserAuthenticationRequired
            ?: if (keyAlreadyExisted) false else requireUserAuthentication
        if (keyAlreadyExisted && requireUserAuthentication && !authRequired) {
            throw IllegalStateException("existing key is not user-authentication bound")
        }
        return DeviceKeyInfo(
            alias = keyAlias,
            algorithm = entry.privateKey.algorithm,
            publicKeyDer = pubDer,
            sha256Fingerprint = DeviceKeyFingerprint.fingerprintOfPublicKey(pubDer),
            isStrongBoxBacked = isStrongBox,
            userAuthenticationRequired = authRequired
        )
    }

    override fun publicKeyDer(): ByteArray? {
        val keyStore = loadKeyStore()
        val cert = keyStore.getCertificate(keyAlias) ?: return null
        return cert.publicKey?.encoded
    }

    override fun signChallenge(bytes: ByteArray): ByteArray {
        require(bytes.isNotEmpty()) { "challenge bytes must not be empty" }
        val keyStore = loadKeyStore()
        val entry = keyStore.getEntry(keyAlias, null) as? KeyStore.PrivateKeyEntry
            ?: throw IllegalStateException("Device key not found; call ensureKeyPair() first")
        val signature = Signature.getInstance(SIGNATURE_ALGORITHM)
        signature.initSign(entry.privateKey)
        signature.update(bytes)
        return signature.sign()
    }

    override fun deleteKey() {
        val keyStore = loadKeyStore()
        if (keyStore.containsAlias(keyAlias)) {
            keyStore.deleteEntry(keyAlias)
        }
    }

    private fun generateKeyPairWithFallback(requireUserAuthentication: Boolean): Boolean = try {
        generateWithSpec(useStrongBox = true, requireUserAuthentication = requireUserAuthentication)
        true
    } catch (_: StrongBoxUnavailableException) {
        generateWithSpec(useStrongBox = false, requireUserAuthentication = requireUserAuthentication)
        false
    } catch (_: ProviderException) {
        // Some OEM Keymaster stacks report StrongBox unavailability via ProviderException.
        generateWithSpec(useStrongBox = false, requireUserAuthentication = requireUserAuthentication)
        false
    }

    private fun generateWithSpec(useStrongBox: Boolean, requireUserAuthentication: Boolean) {
        val kpg = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, ANDROID_KEYSTORE)
        val builder = KeyGenParameterSpec.Builder(
            keyAlias,
            KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY
        )
            .setAlgorithmParameterSpec(ECGenParameterSpec(EC_CURVE))
            .setDigests(KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA512)
            .setIsStrongBoxBacked(useStrongBox)
            .setUserAuthenticationRequired(requireUserAuthentication)

        if (requireUserAuthentication) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                builder.setUserAuthenticationParameters(
                    0,
                    KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL
                )
            } else {
                @Suppress("DEPRECATION")
                builder.setUserAuthenticationValidityDurationSeconds(-1)
            }
        }

        kpg.initialize(builder.build())
        kpg.generateKeyPair()
    }

    private fun readKeyInfo(privateKey: PrivateKey): KeyInfo? = try {
        val factory = KeyFactory.getInstance(privateKey.algorithm, ANDROID_KEYSTORE)
        factory.getKeySpec(privateKey, KeyInfo::class.java)
    } catch (_: Exception) {
        null
    }

    private fun isStrongBoxFromKeyInfo(keyInfo: KeyInfo?): Boolean {
        if (keyInfo == null) return false
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            keyInfo.securityLevel == KeyProperties.SECURITY_LEVEL_STRONGBOX
        } else {
            // API 29-30 KeyInfo does not distinguish StrongBox from TEE for existing keys.
            false
        }
    }

    companion object {
        const val ANDROID_KEYSTORE: String = "AndroidKeyStore"
        const val DEFAULT_KEY_ALIAS: String = "mikasa_device_ec_p256"
        private const val EC_CURVE = "secp256r1"
        private const val SIGNATURE_ALGORITHM = "SHA256withECDSA"
    }
}
