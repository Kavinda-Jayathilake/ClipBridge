package io.github.kavindajayathilake.clipbridge

import android.app.StatusBarManager
import android.content.ComponentName
import android.graphics.drawable.Icon as AndroidIcon
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val TOTAL_STEPS = 4
private val FieldShape = RoundedCornerShape(16.dp)

/**
 * The step-by-step guide shown until the tablet is paired.
 *
 * 1 Welcome (only the very first time the app is opened; it also adds the Send tile),
 * 2 Find your laptop, 3 Check the laptop's certificate, 4 Pairing code.
 * After the last step onPaired() opens the home screen.
 */
@Composable
fun OnboardingFlow(onPaired: () -> Unit) {
    val context = LocalContext.current
    // The welcome page is for the first app start only; later (after Forget) start at "find your laptop".
    val firstStep = remember { if (Store.welcomed(context)) 1 else 0 }
    var step by rememberSaveable { mutableIntStateOf(firstStep) }
    var manual by rememberSaveable { mutableStateOf(false) }
    var address by rememberSaveable { mutableStateOf("") }
    var hostName by rememberSaveable { mutableStateOf("") }

    // Back works until the tablet is paired; after that there is nothing to go back to.
    BackHandler(enabled = step in (firstStep + 1)..3 || manual) {
        if (manual) manual = false else step -= 1
    }

    when {
        step == 1 && manual -> ManualAddressStep(
            onDone = { a ->
                address = a
                hostName = ""
                manual = false
                step = 2
            },
            onBack = { manual = false }
        )
        step == 0 -> WelcomeStep(onNext = {
            Store.setWelcomed(context)
            step = 1
        })
        step == 1 -> FindLaptopStep(
            onPicked = { l ->
                address = "https://${l.host}:${l.port}"
                hostName = l.hostName
                step = 2
            },
            onManual = { manual = true },
            onBack = if (firstStep == 0) ({ step = 0 }) else null
        )
        step == 2 -> VerifyStep(address = address, onTrusted = { step = 3 }, onBack = { step = 1 })
        else -> CodeStep(
            address = address,
            hostName = hostName,
            onPaired = onPaired,
            onBack = { step = 2 }
        )
    }
}

/** A command the user has to type on the laptop, in a box that looks like a terminal. */
@Composable
private fun CommandBox(command: String) {
    Card(
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        Text(
            command,
            style = MaterialTheme.typography.titleMedium.copy(fontFamily = FontFamily.Monospace),
            modifier = Modifier.padding(16.dp)
        )
    }
}

/** The frame every step uses: progress at the top, content in the middle, buttons at the bottom. */
@Composable
private fun StepFrame(
    step: Int,
    content: @Composable () -> Unit,
    buttons: @Composable () -> Unit
) {
    Box(Modifier.fillMaxSize().safeDrawingPadding(), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 560.dp).fillMaxSize().padding(horizontal = 24.dp, vertical = 16.dp)
        ) {
            Text(
                "Step $step of $TOTAL_STEPS",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(8.dp))
            LinearProgressIndicator(
                progress = { step / TOTAL_STEPS.toFloat() },
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(24.dp))
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) { content() }
            Spacer(Modifier.height(16.dp))
            buttons()
        }
    }
}

@Composable
private fun WelcomeStep(onNext: () -> Unit) {
    val context = LocalContext.current

    // Ask Android to add the "Send clipboard" tile, then go on whatever the answer is.
    fun addTileAndContinue() {
        try {
            val sbm = context.getSystemService(StatusBarManager::class.java)
            sbm.requestAddTileService(
                ComponentName(context, SendTileService::class.java),
                "Send clipboard",
                AndroidIcon.createWithResource(context, R.drawable.ic_tile),
                context.mainExecutor
            ) { _ -> onNext() }
        } catch (e: Exception) {
            onNext()
        }
    }

    StepFrame(
        step = 1,
        content = {
            Spacer(Modifier.height(24.dp))
            Box(
                Modifier.size(72.dp).background(MaterialTheme.colorScheme.primaryContainer, CircleShape),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    "⇄",
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.onPrimaryContainer
                )
            }
            Spacer(Modifier.height(24.dp))
            Text("Welcome to ClipBridge", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(12.dp))
            Text(
                "Copy on your laptop, paste on this tablet. Copy here, paste on the laptop. " +
                    "Text and pictures, over your own Wi-Fi, with nothing sent to the internet.",
                style = MaterialTheme.typography.bodyLarge
            )
            Spacer(Modifier.height(24.dp))
            Card(
                shape = RoundedCornerShape(20.dp),
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.secondaryContainer
                ),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(Modifier.padding(16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        // A small picture of the tile, like it will look in the quick panel.
                        Box(
                            Modifier
                                .size(56.dp)
                                .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(16.dp)),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(
                                "⇄",
                                style = MaterialTheme.typography.titleMedium,
                                color = MaterialTheme.colorScheme.onPrimary
                            )
                        }
                        Spacer(Modifier.size(16.dp))
                        Column {
                            Text("Send clipboard", style = MaterialTheme.typography.titleMedium)
                            Text(
                                "Copy something, tap this tile, and it goes to your laptop.",
                                style = MaterialTheme.typography.bodyMedium
                            )
                        }
                    }
                    Spacer(Modifier.height(12.dp))
                    Text(
                        "Tip: after it is added, drag it to the first page of the quick panel.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.75f)
                    )
                }
            }
        },
        buttons = {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    "Android will ask to add the tile. Tap Add.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Spacer(Modifier.height(8.dp))
                Button(onClick = { addTileAndContinue() }, modifier = Modifier.fillMaxWidth()) {
                    Text("Get started")
                }
            }
        }
    )
}

@Composable
private fun FindLaptopStep(
    onPicked: (Laptop) -> Unit,
    onManual: () -> Unit,
    onBack: (() -> Unit)?
) {
    val context = LocalContext.current
    var round by rememberSaveable { mutableIntStateOf(0) }
    var laptops by remember { mutableStateOf(listOf<Laptop>()) }
    var searching by remember { mutableStateOf(true) }
    var note by remember { mutableStateOf("") }

    // Start looking when the screen opens (and again for every "Search again"); stop when it closes.
    DisposableEffect(round) {
        laptops = emptyList()
        note = ""
        val stop = findLaptops(
            context,
            onFound = { l -> if (laptops.none { it.host == l.host }) laptops = laptops + l },
            onMessage = { m -> if (m != "Searching...") note = m }
        )
        onDispose { stop() }
    }
    LaunchedEffect(round) {
        searching = true
        delay(8000)
        searching = false
    }

    StepFrame(
        step = 2,
        content = {
            Text("Find your laptop", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(12.dp))
            Text(
                "On the laptop, open a terminal and run:",
                style = MaterialTheme.typography.bodyLarge
            )
            Spacer(Modifier.height(8.dp))
            CommandBox("clipbridge start")
            Spacer(Modifier.height(8.dp))
            Text(
                "Both devices must be on the same Wi-Fi.",
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(24.dp))

            if (laptops.isNotEmpty()) {
                Text("Tap your laptop:", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                laptops.forEach { l ->
                    Card(
                        shape = RoundedCornerShape(16.dp),
                        colors = CardDefaults.cardColors(
                            containerColor = MaterialTheme.colorScheme.primaryContainer
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp)
                            .clickable { onPicked(l) }
                    ) {
                        Column(Modifier.padding(16.dp)) {
                            Text(l.name, style = MaterialTheme.typography.titleMedium)
                            Text(
                                l.host,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onPrimaryContainer
                            )
                        }
                    }
                }
            } else if (searching) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 3.dp)
                    Spacer(Modifier.size(12.dp))
                    Text("Looking for your laptop...", style = MaterialTheme.typography.bodyLarge)
                }
            } else {
                Text("No laptop found yet.", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Check that the laptop is running ClipBridge and that both devices are on " +
                        "the same Wi-Fi. Some networks, such as campus Wi-Fi, stop devices from " +
                        "seeing each other. USB tethering from this tablet works around that.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (note.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(note, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
            }
        },
        buttons = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { round += 1 }, modifier = Modifier.fillMaxWidth()) {
                    Text("Search again")
                }
                TextButton(onClick = onManual, modifier = Modifier.fillMaxWidth()) {
                    Text("Can't find it? Type the address myself")
                }
                if (onBack != null) {
                    TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
                }
            }
        }
    )
}


/** Normalises what the user typed: adds https:// and the port 8000 when they are missing. */
private fun normalizeAddress(raw: String): String? {
    var a = raw.trim().trimEnd('/')
    if (a.isEmpty() || a.startsWith("http://")) return null
    if (!a.startsWith("https://")) a = "https://$a"
    if (!Regex(":\\d+$").containsMatchIn(a)) a += ":8000"
    return a
}

@Composable
private fun ManualAddressStep(onDone: (String) -> Unit, onBack: () -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    StepFrame(
        step = 2,
        content = {
            Text("Type the laptop's address", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(12.dp))
            Text(
                "Use the laptop's IP address, for example 192.168.1.20. " +
                    "On the laptop you can find it by running:",
                style = MaterialTheme.typography.bodyLarge
            )
            Spacer(Modifier.height(8.dp))
            CommandBox("ip -br a")
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(
                value = text,
                onValueChange = { text = it; error = null },
                label = { Text("Address") },
                placeholder = { Text("192.168.1.20") },
                singleLine = true,
                shape = FieldShape,
                isError = error != null,
                supportingText = { Text(error ?: "The port (8000) is added for you.") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth()
            )
        },
        buttons = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = {
                        val a = normalizeAddress(text)
                        if (a == null) error = "Please type an address like 192.168.1.20" else onDone(a)
                    },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Continue") }
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
            }
        }
    )
}

/** Step 3: download the laptop's certificate and let the user compare its fingerprint. */
@Composable
private fun VerifyStep(address: String, onTrusted: () -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    var attempt by rememberSaveable { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    var pem by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var mismatch by remember { mutableStateOf(false) }

    LaunchedEffect(attempt) {
        loading = true
        error = null
        pem = null
        mismatch = false
        try {
            pem = withContext(Dispatchers.IO) { Api.fetchCa(address) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "unknown error"
        }
        loading = false
    }

    val certificate = pem
    StepFrame(
        step = 3,
        content = {
            Text("Is this your laptop?", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(12.dp))
            when {
                loading -> Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 3.dp)
                    Spacer(Modifier.size(12.dp))
                    Text("Contacting your laptop...", style = MaterialTheme.typography.bodyLarge)
                }
                error != null -> {
                    Text("Could not reach the laptop.", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Check that ClipBridge is running on it (clipbridge start) and that both " +
                            "devices are on the same network.",
                        style = MaterialTheme.typography.bodyLarge
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Details: $error",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                certificate != null && mismatch -> {
                    Text("Stop here.", style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.error)
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "If the fingerprints are different, something else on this network may " +
                            "be pretending to be your laptop. Do not continue. Go back and try " +
                            "again, on a network you trust.",
                        style = MaterialTheme.typography.bodyLarge
                    )
                }
                certificate != null -> {
                    Text("On the laptop, run:", style = MaterialTheme.typography.bodyLarge)
                    Spacer(Modifier.height(8.dp))
                    CommandBox("clipbridge pair")
                    Spacer(Modifier.height(12.dp))
                    Text(
                        "It prints a fingerprint. Check that it is the same as this one:",
                        style = MaterialTheme.typography.bodyLarge
                    )
                    Spacer(Modifier.height(8.dp))
                    Card(
                        shape = RoundedCornerShape(16.dp),
                        colors = CardDefaults.cardColors(
                            containerColor = MaterialTheme.colorScheme.primaryContainer
                        ),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(
                            Trust.fingerprint(certificate)
                                .split(":").chunked(8).joinToString("\n") { it.joinToString(":") },
                            style = TextStyle(
                                fontFamily = FontFamily.Monospace,
                                fontSize = 17.sp,
                                lineHeight = 26.sp
                            ),
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                            modifier = Modifier.padding(16.dp)
                        )
                    }
                    Spacer(Modifier.height(12.dp))
                    Text(
                        "The same command also prints a 6-digit code. You need it on the next " +
                            "screen, and it works for 2 minutes.",
                        style = MaterialTheme.typography.bodyLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        },
        buttons = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (certificate != null && !mismatch) {
                    Button(
                        onClick = {
                            Store.saveCa(context, certificate)
                            onTrusted()
                        },
                        modifier = Modifier.fillMaxWidth()
                    ) { Text("Yes, they are the same") }
                    OutlinedButton(onClick = { mismatch = true }, modifier = Modifier.fillMaxWidth()) {
                        Text("No, they are different")
                    }
                }
                if (error != null) {
                    Button(onClick = { attempt += 1 }, modifier = Modifier.fillMaxWidth()) {
                        Text("Try again")
                    }
                }
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
            }
        }
    )
}

/** Step 4: type the 6-digit code from the laptop. */
@Composable
private fun CodeStep(address: String, hostName: String, onPaired: () -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var code by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    fun pair() {
        busy = true
        error = null
        scope.launch {
            try {
                Trust.expectedName = hostName.ifBlank { null }
                val token = withContext(Dispatchers.IO) { Api.pair(address, code, Build.MODEL) }
                Store.save(context, address, token)
                Store.saveName(context, hostName)
                onPaired()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message ?: "Pairing failed"
            }
            busy = false
        }
    }

    StepFrame(
        step = 4,
        content = {
            Text("Enter the pairing code", style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(12.dp))
            Text(
                "Look at the laptop's terminal, where clipbridge pair printed a 6-digit code, " +
                    "and type it here.",
                style = MaterialTheme.typography.bodyLarge
            )
            Spacer(Modifier.height(8.dp))
            Text(
                "The code works for 2 minutes. If it has run out, run clipbridge pair again.",
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(24.dp))
            OutlinedTextField(
                value = code,
                onValueChange = { v -> code = v.filter { it.isDigit() }.take(6); error = null },
                singleLine = true,
                shape = FieldShape,
                isError = error != null,
                supportingText = { error?.let { Text(it) } },
                textStyle = TextStyle(
                    fontFamily = FontFamily.Monospace,
                    fontSize = 30.sp,
                    letterSpacing = 8.sp,
                    textAlign = TextAlign.Center
                ),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
        },
        buttons = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    enabled = code.length == 6 && !busy,
                    onClick = { pair() },
                    modifier = Modifier.fillMaxWidth()
                ) { Text(if (busy) "Pairing..." else "Pair") }
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
            }
        }
    )
}
