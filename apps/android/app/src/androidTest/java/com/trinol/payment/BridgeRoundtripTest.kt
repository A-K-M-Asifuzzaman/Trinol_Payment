package com.trinol.payment

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class BridgeRoundtripTest {
    @Test
    fun pairSignQueueUploadAgainstLocalApi() = runBlocking {
        val origin = InstrumentationRegistry.getArguments().getString("api")
        assumeTrue(
            "Pass -Pandroid.testInstrumentationRunnerArguments.api=http://10.0.2.2:8001",
            origin != null,
        )
        require(origin!!.startsWith("http://10.0.2.2:"))
        fun request(path: String, data: JSONObject? = null, token: String? = null): String {
            val connection = URL(origin + path).openConnection() as HttpURLConnection
            connection.connectTimeout = 10000
            connection.readTimeout = 10000
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (data != null) {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(data.toString().toByteArray()) }
            }
            try {
                assertTrue("Local API request failed", connection.responseCode in 200..299)
                return connection.inputStream.bufferedReader().use { it.readText() }
            } finally {
                connection.disconnect()
            }
        }
        val pair =
            JSONObject(
                request(
                    "/api/v1/auth/register",
                    JSONObject()
                        .put("email", "android-${UUID.randomUUID()}@example.com")
                        .put("password", UUID.randomUUID().toString())
                        .put("organization_name", "Android runtime test"),
                )
            )
        val token = pair.getString("access_token")
        val org =
            JSONObject(request("/api/v1/auth/me", token = token))
                .getJSONArray("organizations")
                .getJSONObject(0)
                .getString("id")
        val receiver =
            JSONObject(
                request(
                    "/api/v1/organizations/$org/receivers",
                    JSONObject()
                        .put("provider", "BKASH")
                        .put("phone", "01712345678")
                        .put("label", "Android fixture")
                        .put("environment", "test"),
                    token,
                )
            )
        val pairing =
            JSONObject(
                    request(
                        "/api/v1/organizations/$org/devices/pairings",
                        JSONObject().put("receiver_id", receiver.getString("id")),
                        token,
                    )
                )
                .put("api_url", origin)
        val context = ApplicationProvider.getApplicationContext<Context>()
        val bridge = Bridge(context)
        bridge.pair(Pairing.parse(pairing.toString(), true))
        assertEquals("test", bridge.environment)
        bridge.syncClock()
        bridge.heartbeat(0)
        bridge.fixture(context, "01812345678", "500.00", "ANDROID-TEST")
        val dao = QueueDatabase.get(context).events()
        withTimeout(60000) { while (dao.depth() != 0) delay(500) }
        val transactions =
            JSONArray(request("/api/v1/organizations/$org/transactions", token = token))
        assertEquals(1, transactions.length())
        val transaction = transactions.getJSONObject(0)
        assertEquals(50000, transaction.getInt("amount_minor"))
        assertEquals("01*****5678", transaction.getString("sender_masked"))
        assertEquals("ANDROID-TEST", transaction.getString("payment_reference"))
        assertFalse(transaction.toString().contains("01812345678"))
        request("/api/v1/organizations/$org/devices/${bridge.deviceId}/revoke", JSONObject(), token)
        Unit
    }
}
