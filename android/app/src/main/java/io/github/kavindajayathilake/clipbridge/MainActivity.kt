package io.github.kavindajayathilake.clipbridge

import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.mutableStateListOf
import android.content.ClipboardManager
import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import android.content.ClipData
import android.os.Handler
import android.os.Looper

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(Modifier.fillMaxSize()) { ClipboardScreen() }
            }
        }
    }
}

@Composable
fun ClipboardScreen() {
    val context = LocalContext.current
    var shown by remember { mutableStateOf("(nothing read yet)") }
    val log = remember { mutableStateListOf<String>() }

    DisposableEffect(Unit) {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val listener = ClipboardManager.OnPrimaryClipChangedListener {
            val time = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.US)
                .format(java.util.Date())
            val clip = cm.primaryClip
            val text = if (clip == null || clip.itemCount == 0) {
                "(could not read)"
            } else {
                clip.getItemAt(0).coerceToText(context).toString().take(40)
            }
            log.add(0, "$time  $text")
        }
        cm.addPrimaryClipChangedListener(listener)
        onDispose { cm.removePrimaryClipChangedListener(listener) }
    }

    Column(Modifier.safeDrawingPadding().padding(24.dp)) {
        Button(onClick = {
            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val clip = cm.primaryClip
            shown = if (clip == null || clip.itemCount == 0) {
                "(clipboard empty or not readable)"
            } else {
                clip.getItemAt(0).coerceToText(context).toString()
            }
        }) { Text("Read clipboard") }

        Spacer(Modifier.height(8.dp))
        Button(onClick = {
            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val stamp = System.currentTimeMillis() % 100000
            cm.setPrimaryClip(ClipData.newPlainText("test", "hello from ClipBridge $stamp"))
        }) { Text("Copy test text") }

        Spacer(Modifier.height(8.dp))
        Button(onClick = {
            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            Handler(Looper.getMainLooper()).postDelayed({
                val stamp = System.currentTimeMillis() % 100000
                cm.setPrimaryClip(ClipData.newPlainText("test", "delayed write $stamp"))
            }, 10_000)
        }) { Text("Copy in 10 seconds") }

        Spacer(Modifier.height(16.dp))
        Text(shown)
        Spacer(Modifier.height(24.dp))
        Text("Change log (newest first):")
        log.forEach { Text(it) }
    }
}