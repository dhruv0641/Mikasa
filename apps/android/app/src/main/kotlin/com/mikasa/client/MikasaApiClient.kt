package com.mikasa.client

import java.net.URI
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager

/**
 * Strict control-plane API contract models and mTLS-ready client interface matching:
 * - reference/kit/contracts/openapi.yaml
 * - reference/kit/contracts/event.schema.json
 *
 * Security invariants (reference/kit/MIKASA.md §§08, 15):
 * - Zero hardcoded credentials, keys, tokens, or public endpoints.
 * - Cleartext HTTP forbidden; HTTPS + approved host + device mTLS + short bearer session required.
 * - Local emergency stop must run offline immediately without depending on remote POST /v1/stop.
 */
private val UUID_REGEX = Regex(
    "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
private val SHA256_HEX_REGEX = Regex("^[a-f0-9]{64}$")

internal fun requireUuid(value: String, field: String): String {
    require(UUID_REGEX.matches(value)) { "$field must be a valid UUID string" }
    return value
}

internal fun requireSha256Hex(value: String, field: String): String {
    require(SHA256_HEX_REGEX.matches(value)) { "$field must be 64 lowercase hex characters" }
    return value
}

enum class TaskOp(val wireValue: String) {
    ALARM_SET("alarm.set"),
    REMINDER_SET("reminder.set"),
    CHAT_REPLY("chat.reply"),
    MESSAGE_DRAFT("message.draft"),
    MESSAGE_SEND("message.send"),
    MAIL_SEND("mail.send"),
    SCREEN_EXPLAIN("screen.explain"),
    RESEARCH_LOOKUP("research.lookup"),
    APP_OPEN("app.open"),
    FILE_READ("file.read"),
    FILE_WRITE("file.write"),
    FILE_UPLOAD("file.upload");

    companion object {
        private val byWire = entries.associateBy { it.wireValue }

        fun fromWire(value: String): TaskOp =
            byWire[value] ?: throw IllegalArgumentException("Unknown task op: $value")
    }
}

enum class TaskState(val wireValue: String) {
    READY("ready"),
    LEASED("leased"),
    WAITING("waiting"),
    APPROVED("approved"),
    DISPATCHED("dispatched"),
    UNKNOWN("unknown"),
    VERIFIED("verified"),
    FAILED("failed"),
    CANCELLED("cancelled"),
    EXPIRED("expired");

    companion object {
        private val byWire = entries.associateBy { it.wireValue }

        fun fromWire(value: String): TaskState =
            byWire[value] ?: throw IllegalArgumentException("Unknown task state: $value")
    }
}

enum class ApprovalDecision(val wireValue: String) {
    APPROVE("approve"),
    DENY("deny");

    companion object {
        private val byWire = entries.associateBy { it.wireValue }

        fun fromWire(value: String): ApprovalDecision =
            byWire[value] ?: throw IllegalArgumentException("Unknown approval decision: $value")
    }
}

enum class EventKind(val wireValue: String) {
    TASK_ACCEPTED("task.accepted"),
    TASK_WAITING("task.waiting"),
    EFFECT_DISPATCHED("effect.dispatched"),
    EFFECT_UNKNOWN("effect.unknown"),
    TASK_VERIFIED("task.verified"),
    TASK_FAILED("task.failed"),
    TASK_CANCELLED("task.cancelled"),
    TASK_EXPIRED("task.expired");

    companion object {
        private val byWire = entries.associateBy { it.wireValue }

        fun fromWire(value: String): EventKind =
            byWire[value] ?: throw IllegalArgumentException("Unknown event kind: $value")
    }
}

enum class EventCode(val wireValue: String) {
    OK("ok"),
    POLICY("policy"),
    UNAVAILABLE("unavailable"),
    APPROVAL("approval"),
    UNCERTAIN("uncertain"),
    EXPIRED("expired"),
    CANCELLED("cancelled"),
    UNVERIFIED("unverified"),
    BUDGET("budget");

    companion object {
        private val byWire = entries.associateBy { it.wireValue }

        fun fromWire(value: String): EventCode =
            byWire[value] ?: throw IllegalArgumentException("Unknown event code: $value")
    }
}

/** POST /v1/tasks request body (additionalProperties: false). */
data class QueueTaskRequest(
    val target: String,
    val op: TaskOp,
    val argsRef: String,
    val deadlineMs: Long
) {
    init {
        requireUuid(target, "target")
        requireUuid(argsRef, "args_ref")
        require(deadlineMs >= 1L) { "deadline_ms must be >= 1" }
    }
}

/** OpenAPI `#/components/schemas/Task`. */
data class TaskResponse(
    val id: String,
    val state: TaskState,
    val policyVersion: Int
) {
    init {
        requireUuid(id, "id")
        require(policyVersion >= 1) { "policy_version must be >= 1" }
    }
}

/** POST /v1/approvals/{id} request body (additionalProperties: false). */
data class ApprovalRequest(
    val decision: ApprovalDecision,
    val digest: String,
    val assertionRef: String
) {
    init {
        requireSha256Hex(digest, "digest")
        requireUuid(assertionRef, "assertion_ref")
    }
}

/** Strict event envelope matching reference/kit/contracts/event.schema.json. */
data class EventEnvelope(
    val v: Int = SCHEMA_VERSION,
    val id: String,
    val task: String,
    val seq: Long,
    val origin: String,
    val kind: EventKind,
    val timeMs: Long,
    val code: EventCode,
    val policyVersion: Int
) {
    init {
        require(v == SCHEMA_VERSION) { "v must equal $SCHEMA_VERSION" }
        requireUuid(id, "id")
        requireUuid(task, "task")
        require(seq >= 1L) { "seq must be >= 1" }
        requireUuid(origin, "origin")
        require(timeMs >= 0L) { "time_ms must be >= 0" }
        require(policyVersion >= 1) { "policy_version must be >= 1" }
    }

    companion object {
        const val SCHEMA_VERSION: Int = 1
    }
}

sealed class ApiResult<out T> {
    data class Success<T>(val statusCode: Int, val body: T) : ApiResult<T>()
    data class Accepted(val statusCode: Int = 202) : ApiResult<Unit>()
    data object NoContent : ApiResult<Unit>()
    data class Conflict(val reason: String) : ApiResult<Nothing>() // 409
    data class Forbidden(val reason: String) : ApiResult<Nothing>() // 403
    data class NotFound(val reason: String) : ApiResult<Nothing>() // 404
    data class InvalidParameters(val reason: String) : ApiResult<Nothing>() // 422
    data class QuotaExhausted(val reason: String) : ApiResult<Nothing>() // 429
    data class OfflineOrTransportError(val reason: String) : ApiResult<Nothing>()
}

/**
 * Validated private-overlay endpoint configuration.
 * Defaults to the OpenAPI non-routable placeholder host (`device.invalid`).
 */
data class EndpointConfig(
    val baseUrl: String = PLACEHOLDER_BASE_URL,
    val approvedHost: String = PLACEHOLDER_HOST
) {
    init {
        val uri = URI.create(baseUrl)
        require(uri.scheme.equals("https", ignoreCase = true)) {
            "baseUrl must use https (cleartext forbidden)"
        }
        require(!uri.host.isNullOrBlank()) { "baseUrl must include an explicit host" }
        require(approvedHost.isNotBlank()) { "approvedHost must not be blank" }
        require(uri.host.equals(approvedHost, ignoreCase = true)) {
            "baseUrl host must match approvedHost"
        }
    }

    companion object {
        const val PLACEHOLDER_HOST: String = "device.invalid"
        const val PLACEHOLDER_BASE_URL: String = "https://$PLACEHOLDER_HOST/v1"
    }
}

/** Android Keystore-backed mutual TLS provider (zero embedded keys or certificates). */
interface DeviceCertificateProvider {
    fun hasEnrolledKey(): Boolean
    fun createSslSocketFactory(): SSLSocketFactory
    fun trustManager(): X509TrustManager
}

/** Short-lived revocable bearer session token provider (never logged or hardcoded). */
interface SessionTokenProvider {
    fun currentBearerToken(): String?
}

interface MikasaApiClient {
    /** POST /v1/tasks with required UUID `Idempotency-Key` header. */
    fun queueTask(idempotencyKey: String, request: QueueTaskRequest): ApiResult<TaskResponse>

    /** GET /v1/tasks/{id}. */
    fun getTask(taskId: String): ApiResult<TaskResponse>

    /** DELETE /v1/tasks/{id} (returns 409 if effect already dispatched). */
    fun cancelTask(taskId: String): ApiResult<Unit>

    /** POST /v1/approvals/{id} (single-use assertion bound to SHA-256 digest). */
    fun decideApproval(approvalId: String, request: ApprovalRequest): ApiResult<Unit>

    /**
     * POST /v1/stop — propagates freeze to paired Dell peer.
     * Local emergency stop MUST commit offline first even if this call fails or times out.
     */
    fun triggerEmergencyStop(): ApiResult<Unit>
}

/**
 * Safe unconfigured scaffold client: validates contracts locally and fails closed without
 * making network calls or returning fake success responses.
 */
class UnconfiguredMikasaApiClient(
    val endpointConfig: EndpointConfig = EndpointConfig()
) : MikasaApiClient {
    override fun queueTask(
        idempotencyKey: String,
        request: QueueTaskRequest
    ): ApiResult<TaskResponse> {
        requireUuid(idempotencyKey, "Idempotency-Key")
        return ApiResult.OfflineOrTransportError("transport_not_configured")
    }

    override fun getTask(taskId: String): ApiResult<TaskResponse> {
        requireUuid(taskId, "id")
        return ApiResult.OfflineOrTransportError("transport_not_configured")
    }

    override fun cancelTask(taskId: String): ApiResult<Unit> {
        requireUuid(taskId, "id")
        return ApiResult.OfflineOrTransportError("transport_not_configured")
    }

    override fun decideApproval(
        approvalId: String,
        request: ApprovalRequest
    ): ApiResult<Unit> {
        requireUuid(approvalId, "id")
        return ApiResult.OfflineOrTransportError("transport_not_configured")
    }

    override fun triggerEmergencyStop(): ApiResult<Unit> =
        ApiResult.OfflineOrTransportError("transport_not_configured")
}
