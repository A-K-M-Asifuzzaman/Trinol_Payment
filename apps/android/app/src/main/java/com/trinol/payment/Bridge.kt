package com.trinol.payment

import android.content.Context
import android.os.Build
import android.util.Base64
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.util.UUID
import org.json.JSONObject

class BridgeFailure(val status: Int, val code: String) : Exception(code)

class Bridge(context: Context) {
    val preferences = context.getSharedPreferences("device", Context.MODE_PRIVATE)
    val deviceId: String
        get() = preferences.getString("device_id", "").orEmpty()

    val origin: String
        get() = preferences.getString("origin", "").orEmpty()

    val environment: String
        get() = preferences.getString("environment", "").orEmpty()

    fun stableId(key: String): String =
        preferences.getString(key, null)
            ?: UUID.randomUUID().toString().also { preferences.edit().putString(key, it).commit() }

    private fun exchange(
        base: String,
        path: String,
        body: ByteArray?,
        signed: Boolean = false,
    ): JSONObject {
        val connection =
            URL(validatedOrigin(base, BuildConfig.DEBUG) + path).openConnection()
                as HttpURLConnection
        connection.instanceFollowRedirects = false
        connection.connectTimeout = 15000
        connection.readTimeout = 15000
        try {
            if (body != null) {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                if (signed) {
                    val timestamp =
                        Instant.now().epochSecond + preferences.getLong("clock_offset", 0)
                    val nonce = UUID.randomUUID().toString().replace("-", "")
                    connection.setRequestProperty("X-Device-ID", deviceId)
                    connection.setRequestProperty("X-Device-Timestamp", timestamp.toString())
                    connection.setRequestProperty("X-Device-Nonce", nonce)
                    connection.setRequestProperty(
                        "X-Device-Signature",
                        DeviceKeys.sign(deviceMessage(path, deviceId, timestamp, nonce, body)),
                    )
                }
                connection.outputStream.use { it.write(body) }
            }
            val status = connection.responseCode
            val stream = if (status in 200..299) connection.inputStream else connection.errorStream
            val bytes =
                stream?.use {
                    val buffer = ByteArray(65537)
                    var used = 0
                    while (used < buffer.size) {
                        val count = it.read(buffer, used, buffer.size - used)
                        if (count < 0) break
                        used += count
                    }
                    buffer.copyOf(used)
                } ?: byteArrayOf()
            if (bytes.size > 65536) throw BridgeFailure(502, "RESPONSE_TOO_LARGE")
            val json =
                runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrDefault(JSONObject())
            if (status !in 200..299)
                throw BridgeFailure(
                    status,
                    json.optJSONObject("error")?.optString("code") ?: "HTTP_ERROR",
                )
            return json
        } finally {
            connection.disconnect()
        }
    }

    fun pair(pairing: Pairing) {
        require(deviceId.isEmpty()) {
            "Already paired; revoke this identity before resetting app data"
        }
        val key = DeviceKeys.publicKey()
        val installation = stableId("installation_id")
        val device = stableId("device_uuid")
        val data =
            JSONObject()
                .put("pairing_id", pairing.id)
                .put("token", pairing.token)
                .put("installation_id", installation)
                .put("device_uuid", device)
                .put("public_key", Base64.encodeToString(key, Base64.NO_WRAP))
                .put(
                    "signature",
                    DeviceKeys.sign(
                        pairingMessage(pairing.id, pairing.challenge, installation, device, key)
                    ),
                )
                .put("label", "Android companion")
                .put("model", Build.MODEL.take(120))
                .put("app_version", BuildConfig.VERSION_NAME)
        val result =
            exchange(
                pairing.origin,
                "/api/v1/devices/pair",
                data.toString().toByteArray(Charsets.UTF_8),
            )
        preferences
            .edit()
            .putString("origin", pairing.origin)
            .putString("device_id", result.getString("id"))
            .putString("receiver_id", result.getString("receiver_id"))
            .putString("provider", result.getString("provider"))
            .putString("environment", result.getString("environment"))
            .commit()
    }

    fun syncClock() {
        val time = exchange(origin, "/api/v1/devices/time", null).getLong("unix_seconds")
        val offset = time - Instant.now().epochSecond
        require(kotlin.math.abs(offset) <= 3600) { "Correct the device clock before syncing" }
        preferences.edit().putLong("clock_offset", offset).apply()
    }

    fun heartbeat(depth: Int) {
        val body =
            JSONObject()
                .put("queue_depth", depth)
                .put("background_ready", environment == "test")
                .put("parser_version", ProviderParserRegistry.version)
                .put("app_version", BuildConfig.VERSION_NAME)
                .toString()
                .toByteArray(Charsets.UTF_8)
        exchange(origin, "/api/v1/devices/heartbeat", body, true)
        preferences
            .edit()
            .putLong("last_heartbeat", System.currentTimeMillis())
            .putString("last_error", "")
            .apply()
    }

    fun upload(body: String) {
        exchange(origin, "/api/v1/devices/events", body.toByteArray(Charsets.UTF_8), true)
    }

    suspend fun fixture(context: Context, sender: String, amount: String, reference: String) {
        require(environment == "test") { "Fixtures are available only for test receivers" }
        val provider = preferences.getString("provider", "").orEmpty()
        val eventId = UUID.randomUUID().toString()
        val message =
            "TRINOL_TEST $provider received BDT $amount from $sender; tx ${eventId.replace("-", "").uppercase()}" +
                if (reference.isBlank()) "" else "; ref $reference"
        val observation =
            ProviderParserRegistry.parsers[provider]?.parse(message, Instant.now().toString())
                ?: error(
                    "Use 01XXXXXXXXX, an amount such as 500.00, and an optional uppercase reference"
                )
        val body =
            JSONObject()
                .put("event_id", eventId)
                .put("receiver_id", preferences.getString("receiver_id", ""))
                .put("provider", observation.provider)
                .put("sender", observation.sender)
                .put("amount_minor", observation.amountMinor)
                .put("currency", "BDT")
                .put("provider_transaction_id", observation.transactionId)
                .put("payment_reference", observation.reference ?: JSONObject.NULL)
                .put("occurred_at", observation.occurredAt)
                .put("source_hash", observation.sourceHash)
                .put("parser_version", ProviderParserRegistry.version)
                .put("confidence", 100)
                .put("source", "SIMULATOR")
                .toString()
        val dao = QueueDatabase.get(context).events()
        require(dao.depth() < 10000) { "Queue is full; sync before adding more fixtures" }
        dao.insert(QueuedEvent(eventId, QueueCipher.encrypt(body), System.currentTimeMillis()))
        SyncWorker.schedule(context)
    }
}
