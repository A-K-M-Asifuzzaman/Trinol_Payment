package com.trinol.payment

import org.junit.Assert.*
import org.junit.Test

class ProtocolTest {
    @Test
    fun canonicalSigningBytesBindPathAndBody() {
        val body = "{}".toByteArray()
        val message = String(deviceMessage("/api/v1/devices/events", "device", 123, "nonce", body))
        assertEquals(
            "payflux-device-v1\nPOST\n/api/v1/devices/events\ndevice\n123\nnonce\n44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a",
            message,
        )
        assertFalse(message.endsWith("\n"))
        assertNotEquals(message, String(deviceMessage("/other", "device", 123, "nonce", body)))
        assertNotEquals(
            message,
            String(
                deviceMessage("/api/v1/devices/events", "device", 123, "nonce", "{ }".toByteArray())
            ),
        )
    }

    @Test
    fun safeOriginsOnly() {
        assertEquals("https://api.example.com", validatedOrigin("https://api.example.com/", false))
        assertEquals("http://10.0.2.2:8000", validatedOrigin("http://10.0.2.2:8000", true))
        listOf(
                "http://example.com",
                "https://user:pass@example.com",
                "https://example.com/path",
                "https://example.com?token=x",
            )
            .forEach { assertTrue(runCatching { validatedOrigin(it, false) }.isFailure) }
    }

    @Test
    fun allProvidersRejectPrivateOrUnrecognizedMessages() {
        ProviderParserRegistry.parsers.forEach { (provider, parser) ->
            val fixture =
                "TRINOL_TEST $provider received BDT 500.01 from 01812345678; tx TEST1234; ref ORDER-1"
            val parsed = parser.parse(fixture, "2026-09-08T10:00:00Z")!!
            assertEquals(50001L, parsed.amountMinor)
            assertEquals("8801812345678", parsed.sender)
            assertEquals("ORDER-1", parsed.reference)
            assertNotNull(parser.parse(fixture.substringBefore("; ref"), "2026-09-08T10:00:00Z"))
            listOf(
                    "Your OTP is 123456",
                    "Your PIN is 1234",
                    "Hello",
                    fixture + " OTP 123456",
                    fixture.replace("500.01", "-1.00"),
                    fixture.replace("500.01", "0.00"),
                    fixture.replace("500.01", "1.001"),
                    fixture.replace("018", "012"),
                    "x".repeat(1000),
                )
                .forEach { assertNull(parser.parse(it, "2026-09-08T10:00:00Z")) }
            assertNull(parser.parse(fixture, "invalid-time"))
        }
    }
}
