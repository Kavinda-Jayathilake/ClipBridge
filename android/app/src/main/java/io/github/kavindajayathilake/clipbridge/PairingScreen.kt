package io.github.kavindajayathilake.clipbridge

import android.os.Build
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.runtime.LaunchedEffect
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.foundation.layout.Row
import android.app.StatusBarManager
import android.content.ComponentName
import android.graphics.drawable.Icon
import kotlinx.coroutines.delay

@Composable
fun PairingScreen(initialAddress: String? = null, initialName: String = "") {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var token by remember { mutableStateOf(Store.token(context)) }
    var address by remember { mutableStateOf(initialAddress ?: Store.server(context) ?: "https://") }
    var code by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var latestText by remember { mutableStateOf<String?>(null) }
    val syncStatus by SyncState.status.collectAsState()
    val syncMessage by SyncState.message.collectAsState()
    val notifLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { }
    var trustedCa by remember { mutableStateOf(Store.ca(context)) }
    var pendingCa by remember { mutableStateOf<String?>(null) }
    var laptops by remember { mutableStateOf(listOf<Laptop>()) }
    var verifyName by remember { mutableStateOf(initialName) }

    LaunchedEffect(token) {
        val intent = Intent(context, SyncService::class.java)
        if (token != null) {
            if (context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
            context.startForegroundService(intent)
        } else {
            context.stopService(intent)
        }
    }

    LaunchedEffect(syncStatus) {
        if (syncStatus == "rejected") {
            token = null
            trustedCa = Store.ca(context)
        }
    }

    Column(Modifier.safeDrawingPadding().padding(24.dp)) {
        if (token != null) {
            Text("Paired with ${Store.server(context) ?: address}")
            Text("Background sync: $syncStatus")
            Text(syncMessage)
            Spacer(Modifier.height(12.dp))
            Button(onClick = {
                token?.let { t ->
                    scope.launch {
                        try {
                            val l = withContext(Dispatchers.IO) { Api.latest(address, t) }
                            if (l.kind == "text") {
                                latestText = l.text
                                status = "Latest item: text #${l.seq}"
                            } else {
                                latestText = null
                                status = "Latest item is an image (${l.size} bytes); images come later."
                            }
                        } catch (e: UnauthorizedException) {
                            Store.clear(context)
                            token = null
                            status = e.message ?: "Not paired"
                        } catch (e: Exception) {
                            status = "Failed: ${e.message}"
                        }
                    }
                }
            }) { Text("Fetch latest from laptop") }

            Spacer(Modifier.height(12.dp))
            Button(onClick = {
                val sbm = context.getSystemService(StatusBarManager::class.java)
                sbm.requestAddTileService(
                    ComponentName(context, SendTileService::class.java),
                    "Send clipboard",
                    Icon.createWithResource(context, R.drawable.ic_tile),
                    context.mainExecutor
                ) { result ->
                    status = when (result) {
                        StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_ADDED -> "Tile added."
                        StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_ALREADY_ADDED -> "The tile is already there."
                        StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_NOT_ADDED -> "Tile not added."
                        else -> "Could not add the tile (code $result)."
                    }
                }
            }) { Text("Add 'Send clipboard' tile") }

            latestText?.let { txt ->
                Spacer(Modifier.height(12.dp))
                Text(txt.take(500))
                Spacer(Modifier.height(8.dp))
                Button(onClick = {
                    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("ClipBridge", txt))
                    status = "Copied to this tablet's clipboard."
                }) { Text("Copy to tablet clipboard") }
            }

            Spacer(Modifier.height(24.dp))
            Button(onClick = {
                token?.let { t ->
                    scope.launch {
                        status = withContext(Dispatchers.IO) {
                            try {
                                Api.forget(address, t)
                                "Device removed from the server."
                            } catch (e: Exception) {
                                "Server not reached; removed only on this tablet."
                            }
                        }
                        Store.clear(context)
                        trustedCa = null
                        token = null
                    }
                }
            }) { Text("Forget this device") }
        } else {
            Text("Server address")
            OutlinedTextField(
                value = address,
                onValueChange = { address = it; verifyName = "" },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(12.dp))
            val trusted = trustedCa
            val pending = pendingCa
            if (trusted != null) {
                Text("Trusted CA fingerprint:")
                Text(Trust.fingerprint(trusted))
            } else if (pending != null) {
                Text("CA fingerprint from the server:")
                Text(Trust.fingerprint(pending))
                Text("Compare it with the one printed by server/pair.py on the laptop.")
                Row {
                    Button(onClick = {
                        Store.saveCa(context, pending)
                        trustedCa = pending
                        pendingCa = null
                        status = "CA trusted."
                    }) { Text("They match: trust") }
                    Spacer(Modifier.padding(4.dp))
                    Button(onClick = {
                        pendingCa = null
                        status = "Not trusted."
                    }) { Text("Cancel") }
                }
            } else {
                Button(onClick = {
                    status = "Fetching..."
                    scope.launch {
                        try {
                            pendingCa = withContext(Dispatchers.IO) { Api.fetchCa(address) }
                            status = "Check the fingerprint, then trust it."
                        } catch (e: Exception) {
                            status = "Failed: ${e.message}"
                        }
                    }
                }) { Text("Fetch CA certificate") }
            }
            Spacer(Modifier.height(12.dp))
            Text("Pairing code (run server/pair.py on the laptop)")
            OutlinedTextField(
                value = code,
                onValueChange = { code = it },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(8.dp))
            Button(onClick = {
                laptops = emptyList()
                status = "Searching..."
                val stop = findLaptops(
                    context,
                    onFound = { l ->
                        if (laptops.none { it.host == l.host }) laptops = laptops + l
                        status = "Found ${l.name}"
                    },
                    onMessage = { m -> status = m }
                )
                scope.launch {
                    delay(8000)
                    stop()
                    if (laptops.isEmpty()) status = "No laptop found"
                }
            }) { Text("Find laptops") }
            laptops.forEach { l ->
                Button(onClick = {
                    address = "https://${l.host}:${l.port}"
                    verifyName = l.hostName
                }) {
                    Text("${l.name} (${l.host})")
                }
            }
            Spacer(Modifier.height(12.dp))
            Button(
                enabled = trustedCa != null,
                onClick = {
                status = "Pairing..."
                scope.launch {
                    try {
                        Trust.expectedName = verifyName.ifBlank { null }
                        val newToken = withContext(Dispatchers.IO) {
                            Api.pair(address.trim(), code.trim(), Build.MODEL)
                        }
                        Store.save(context, address.trim(), newToken)
                        Store.saveName(context, verifyName)
                        token = newToken
                        code = ""
                        status = "Paired."
                    } catch (e: Exception) {
                        status = "Failed: ${e.message}"
                    }
                }
            }) { Text("Pair") }
        }
        Spacer(Modifier.height(16.dp))
        Text(status)
    }
}