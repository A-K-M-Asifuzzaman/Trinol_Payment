package com.trinol.payment

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import java.time.Instant
import kotlinx.coroutines.*

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val bridge = Bridge(this)
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                // Foreground-only refresh; WorkManager owns all background work.
                while (isActive) {
                    if (bridge.deviceId.isNotEmpty()) SyncWorker.schedule(this@MainActivity)
                    delay(30_000)
                }
            }
        }
        setContent {
            MaterialTheme(
                colorScheme =
                    if (androidx.compose.foundation.isSystemInDarkTheme())
                        darkColorScheme(primary = Color(0xFF67DFA0), onPrimary = Color(0xFF00391B))
                    else
                        lightColorScheme(
                            primary = Color(0xFF008342),
                            onPrimary = Color.White,
                            background = Color.White,
                            surface = Color.White,
                            onSurface = Color(0xFF0B1635),
                        )
            ) {
                Companion(bridge)
            }
        }
    }

    @Composable
    private fun Companion(bridge: Bridge) {
        val scope = rememberCoroutineScope()
        var page by remember { mutableStateOf("Home") }
        var raw by remember { mutableStateOf("") }
        var pairing by remember { mutableStateOf<Pairing?>(null) }
        var message by remember { mutableStateOf("") }
        var busy by remember { mutableStateOf(false) }
        var revision by remember { mutableIntStateOf(0) }
        var sender by remember { mutableStateOf("01812345678") }
        var amount by remember { mutableStateOf("500.00") }
        var reference by remember { mutableStateOf("") }
        val events by
            remember { QueueDatabase.get(this).events().recent() }
                .collectAsState(initial = emptyList())
        val queueDepth by
            remember { QueueDatabase.get(this).events().observeDepth() }.collectAsState(initial = 0)
        DisposableEffect(Unit) {
            val listener =
                android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, _ ->
                    revision++
                }
            bridge.preferences.registerOnSharedPreferenceChangeListener(listener)
            onDispose { bridge.preferences.unregisterOnSharedPreferenceChangeListener(listener) }
        }
        fun runAction(action: suspend () -> Unit) {
            busy = true
            scope.launch {
                try {
                    withContext(Dispatchers.IO) { action() }
                    message = "Completed"
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    message =
                        "Could not complete the action. Check the pairing, input and Diagnostics, then retry."
                } finally {
                    busy = false
                    revision++
                }
            }
        }
        Surface(Modifier.fillMaxSize()) {
            Column(
                Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text("Trinol Companion", style = MaterialTheme.typography.headlineMedium)
                Text(
                    "Device-observed payment confirmations",
                    style = MaterialTheme.typography.bodyMedium,
                )
                if (bridge.deviceId.isEmpty()) {
                    Text("Welcome", style = MaterialTheme.typography.titleLarge)
                    Text(
                        "Pair a receiver from your organization's dashboard. This build uses sanitized test fixtures; it reads no SMS, contacts or notifications."
                    )
                    OutlinedTextField(
                        raw,
                        { raw = it.take(4096) },
                        label = { Text("Paste pairing JSON") },
                        modifier = Modifier.fillMaxWidth(),
                        minLines = 3,
                    )
                    Button(
                        onClick = {
                            pairing =
                                runCatching { Pairing.parse(raw, BuildConfig.DEBUG) }
                                    .getOrElse {
                                        message =
                                            "Invalid or expired pairing. Request a fresh code."
                                        null
                                    }
                        },
                        enabled = !busy,
                    ) {
                        Text("Review pairing")
                    }
                    OutlinedButton(
                        onClick = {
                            GmsBarcodeScanning.getClient(this@MainActivity)
                                .startScan()
                                .addOnSuccessListener { barcode ->
                                    raw = barcode.rawValue.orEmpty().take(4096)
                                    pairing =
                                        runCatching { Pairing.parse(raw, BuildConfig.DEBUG) }
                                            .getOrNull()
                                    if (pairing == null) message = "QR code is not a valid pairing."
                                }
                                .addOnFailureListener {
                                    message = "Scanner unavailable. Paste the pairing JSON instead."
                                }
                        }
                    ) {
                        Text("Scan pairing QR")
                    }
                    pairing?.let { pending ->
                        Text("Pair confirmation", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Connect this device to ${pending.origin}. Only continue if this is your trusted server."
                        )
                        Button(
                            onClick = {
                                runAction { bridge.pair(pending) }
                                pairing = null
                                raw = ""
                            },
                            enabled = !busy,
                        ) {
                            Text("Confirm pairing")
                        }
                    }
                } else {
                    Text(
                        "${bridge.preferences.getString("provider", "")} · ${bridge.environment.uppercase()}"
                    )
                    listOf(
                            listOf("Home", "Transactions", "Queue"),
                            listOf("Providers", "Diagnostics", "Privacy"),
                            listOf("Settings"),
                        )
                        .forEach { row ->
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                row.forEach { label ->
                                    TextButton(onClick = { page = label }) { Text(label) }
                                }
                            }
                        }
                    Text(page, style = MaterialTheme.typography.titleLarge)
                    when (page) {
                        "Home" -> {
                            Text("$queueDepth queued observations")
                            Text(
                                "Fixture mode only. Do not send real money. Production message collection is disabled."
                            )
                            Button(
                                onClick = {
                                    SyncWorker.schedule(this@MainActivity)
                                    message = "Sync requested. Check Diagnostics for the result."
                                }
                            ) {
                                Text("Sync now")
                            }
                            if (bridge.environment == "test") {
                                OutlinedTextField(
                                    sender,
                                    { sender = it.take(14) },
                                    label = { Text("Test sender number") },
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                OutlinedTextField(
                                    amount,
                                    { amount = it.take(14) },
                                    label = { Text("Amount in BDT (500.00)") },
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                OutlinedTextField(
                                    reference,
                                    { reference = it.take(40) },
                                    label = { Text("Optional payment reference") },
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                Button(
                                    onClick = {
                                        runAction {
                                            bridge.fixture(
                                                this@MainActivity,
                                                sender,
                                                amount,
                                                reference,
                                            )
                                        }
                                    },
                                    enabled = !busy,
                                ) {
                                    Text("Queue test transaction")
                                }
                            }
                        }
                        "Transactions",
                        "Queue" -> {
                            val rows =
                                if (page == "Queue") events.filter { it.state != "SENT" }
                                else events
                            if (rows.isEmpty()) Text("No observations yet.")
                            rows.forEach { event ->
                                Text(
                                    "${event.id.take(8)} · ${event.state} · attempts ${event.attempts}"
                                )
                                Text(
                                    Instant.ofEpochMilli(event.createdAt).toString(),
                                    style = MaterialTheme.typography.bodySmall,
                                )
                                HorizontalDivider()
                            }
                        }
                        "Providers" ->
                            ProviderParserRegistry.parsers.forEach { (provider, parser) ->
                                Text("$provider · ${parser.version} · test fixtures only")
                            }
                        "Diagnostics" -> {
                            key(revision) {
                                val prefs = bridge.preferences
                                Text("API: ${bridge.origin}")
                                Text("Device: ${bridge.deviceId.take(8)}")
                                Text(
                                    "Clock correction: ${prefs.getLong("clock_offset", 0)} seconds"
                                )
                                Text(
                                    "Last heartbeat: ${prefs.getLong("last_heartbeat", 0).let { if (it == 0L) "None" else Instant.ofEpochMilli(it) }}"
                                )
                                Text(
                                    "Last upload check: ${prefs.getLong("last_upload", 0).let { if (it == 0L) "None" else Instant.ofEpochMilli(it) }}"
                                )
                                Text(
                                    "Last error: ${prefs.getString("last_error", "").orEmpty().ifEmpty { "None recorded" }}"
                                )
                                Text(
                                    "Battery optimization: ${if ((getSystemService(Context.POWER_SERVICE) as PowerManager).isIgnoringBatteryOptimizations(packageName)) "Exempt" else "Enabled"}"
                                )
                                Text(
                                    "Background sync is scheduled at Android's 15-minute minimum and may be delayed. Keep the app visible during checkout testing for frequent health updates."
                                )
                            }
                        }
                        "Privacy" ->
                            Text(
                                "No OTP, PIN, password, contact, inbox or unrelated message collection. No AccessibilityService. Keys stay in Android Keystore. Only structured test metadata is queued, encrypted locally, then signed for upload. Raw fixture text is never uploaded. Sent payloads are erased; sent history is pruned after seven days. Unsent observations remain until resolved or app data is cleared."
                            )
                        "Settings" -> {
                            Text(
                                "Version ${BuildConfig.VERSION_NAME}. Revoke the device in your dashboard before clearing app data or reinstalling. Clearing data loses unsent observations."
                            )
                            OutlinedButton(
                                onClick = { startActivity(Intent(Settings.ACTION_SETTINGS)) }
                            ) {
                                Text("Open Android settings")
                            }
                        }
                    }
                }
                if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (message.isNotEmpty()) Text(message, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}
