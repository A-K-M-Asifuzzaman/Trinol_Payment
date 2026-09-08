package com.trinol.payment

import java.net.URI
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID
import org.json.JSONObject

fun sha256(bytes: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

fun pairingMessage(
    id: String,
    challenge: String,
    installation: String,
    device: String,
    publicKey: ByteArray,
): ByteArray =
    listOf("payflux-pair-v1", id, challenge, installation, device, sha256(publicKey))
        .joinToString("\n")
        .toByteArray(Charsets.UTF_8)

fun deviceMessage(
    path: String,
    device: String,
    timestamp: Long,
    nonce: String,
    body: ByteArray,
): ByteArray =
    listOf("payflux-device-v1", "POST", path, device, timestamp.toString(), nonce, sha256(body))
        .joinToString("\n")
        .toByteArray(Charsets.UTF_8)

fun validatedOrigin(value: String, debug: Boolean): String {
    val uri = URI(value)
    require(
        uri.host != null &&
            uri.userInfo == null &&
            uri.query == null &&
            uri.fragment == null &&
            uri.path.orEmpty() in listOf("", "/")
    ) {
        "Use an API origin without a path or credentials"
    }
    require(
        uri.scheme == "https" ||
            (debug &&
                uri.scheme == "http" &&
                uri.host in listOf("localhost", "127.0.0.1", "10.0.2.2"))
    ) {
        "HTTPS is required"
    }
    return value.trimEnd('/')
}

data class Pairing(val id: String, val token: String, val challenge: String, val origin: String) {
    companion object {
        fun parse(raw: String, debug: Boolean): Pairing {
            require(raw.length <= 4096) { "Pairing payload is too large" }
            val json = JSONObject(raw)
            require(json.getString("protocol") == "payflux-pair-v1")
            require(Instant.parse(json.getString("expires_at")).isAfter(Instant.now())) {
                "Pairing expired"
            }
            val id = UUID.fromString(json.getString("pairing_id")).toString()
            val token = json.getString("token")
            val challenge = json.getString("challenge")
            require(
                token.matches(Regex("[A-Za-z0-9_-]{32,128}")) &&
                    challenge.matches(Regex("[A-Za-z0-9_-]{32,128}"))
            )
            return Pairing(id, token, challenge, validatedOrigin(json.getString("api_url"), debug))
        }
    }
}
