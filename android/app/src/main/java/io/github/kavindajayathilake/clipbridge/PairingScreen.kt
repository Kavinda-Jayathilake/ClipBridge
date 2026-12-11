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

@Composable
fun PairingScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var token by remember { mutableStateOf(Store.token(context)) }
    var address by remember { mutableStateOf(Store.server(context) ?: "https://") }
    var code by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var latestText by remember { mutableStateOf<String?>(null) }
    var live by remember { mutableStateOf("") }

    LaunchedEffect(token) {
        val t = token ?: return@LaunchedEffect
        var lastSeq = -1L
        try {
            runSync(address, t, onStatus = { live = it }) { seq ->
                // The first notification after starting only records the current
                // item, like receive.py: starting the app must not overwrite
                // what you just copied.
                if (lastSeq >= 0 && seq != lastSeq) {
                    try {
                        val l = withContext(Dispatchers.IO) { Api.latest(address, t) }
                        if (l.kind == "text") {
                            latestText = l.text
                            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE)
                                    as ClipboardManager
                            cm.setPrimaryClip(ClipData.newPlainText("ClipBridge", l.text))
                            status = "New text from the laptop copied (#${l.seq})"
                        } else {
                            status = "New image #${l.seq} (images come later)"
                        }
                    } catch (e: UnauthorizedException) {
                        throw e
                    } catch (e: Exception) {
                        status = "Fetch failed: ${e.message}"
                    }
                }
                lastSeq = seq
            }
        } catch (e: UnauthorizedException) {
            Store.clear(context)
            token = null
            status = e.message ?: "Not paired"
        }
    }

    Column(Modifier.safeDrawingPadding().padding(24.dp)) {
        if (token != null) {
            Text("Paired with $address")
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
                        token = null
                    }
                }
            }) { Text("Forget this device") }
        } else {
            Text("Server address")
            OutlinedTextField(
                value = address,
                onValueChange = { address = it },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(12.dp))
            Text("Pairing code (run server/pair.py on the laptop)")
            OutlinedTextField(
                value = code,
                onValueChange = { code = it },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(12.dp))
            Button(onClick = {
                status = "Pairing..."
                scope.launch {
                    try {
                        val newToken = withContext(Dispatchers.IO) {
                            Api.pair(address.trim(), code.trim(), Build.MODEL)
                        }
                        Store.save(context, address.trim(), newToken)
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