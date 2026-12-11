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

@Composable
fun PairingScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var token by remember { mutableStateOf(Store.token(context)) }
    var address by remember { mutableStateOf(Store.server(context) ?: "https://") }
    var code by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }

    Column(Modifier.safeDrawingPadding().padding(24.dp)) {
        if (token != null) {
            Text("Paired with $address")
            Spacer(Modifier.height(12.dp))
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