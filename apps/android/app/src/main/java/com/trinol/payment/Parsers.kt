package com.trinol.payment

import java.time.Instant

/** Development fixtures only. Production provider formats require authorized samples and review. */
data class Observation(
    val provider: String,
    val sender: String,
    val amountMinor: Long,
    val transactionId: String,
    val reference: String?,
    val occurredAt: String,
    val sourceHash: String,
)

interface PaymentMessageParser {
    val provider: String
    val version: String

    fun parse(message: String, occurredAt: String): Observation?
}

class FixtureParser(override val provider: String) : PaymentMessageParser {
    override val version = "fixture-1"
    private val pattern =
        Regex(
            "TRINOL_TEST $provider received BDT ([0-9]{1,10})\\.([0-9]{2}) from (01[3-9][0-9]{8}); tx ([A-Z0-9]{6,40})(?:; ref ([A-Z0-9-]{1,40}))?"
        )

    override fun parse(message: String, occurredAt: String): Observation? {
        if (
            message.length > 512 ||
                Regex("(?i)otp|pin|password|verification code").containsMatchIn(message)
        )
            return null
        val match = pattern.matchEntire(message) ?: return null
        if (runCatching { Instant.parse(occurredAt) }.isFailure) return null
        val amount = match.groupValues[1].toLong() * 100 + match.groupValues[2].toLong()
        if (amount !in 1..1_000_000_000_000L) return null
        return Observation(
            provider,
            "88" + match.groupValues[3],
            amount,
            match.groupValues[4],
            match.groupValues[5].ifEmpty { null },
            occurredAt,
            sha256(message.toByteArray(Charsets.UTF_8)),
        )
    }
}

object ProviderParserRegistry {
    val parsers: Map<String, PaymentMessageParser> =
        listOf("BKASH", "NAGAD", "ROCKET", "UPAY").associateWith { FixtureParser(it) }
    const val version = "fixture-1"
}
