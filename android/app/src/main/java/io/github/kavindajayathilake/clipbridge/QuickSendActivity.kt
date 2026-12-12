package io.github.kavindajayathilake.clipbridge

import android.content.ClipboardManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.activity.ComponentActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class QuickSendActivity : ComponentActivity() {
    private var handled = false

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus || handled) return
        handled = true

        val app = applicationContext
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val clip = cm.primaryClip
        val isText = cm.primaryClipDescription?.hasMimeType("text/*") == true
        val text = if (isText && clip != null && clip.itemCount > 0) {
            clip.getItemAt(0).coerceToText(this).toString()
        } else {
            null
        }
        val server = Store.server(app)
        val token = Store.token(app)

        finish() // we only needed the focus for the read above

        if (server == null || token == null) {
            toast(app, "ClipBridge is not paired")
            return
        }
        if (text.isNullOrEmpty()) {
            toast(app, "The clipboard is empty or is not text")
            return
        }
        CoroutineScope(Dispatchers.IO).launch {
            val message = try {
                SyncState.lastSent = text
                Api.sendText(server, token, text)
                "Sent to laptop"
            } catch (e: Exception) {
                SyncState.lastSent = null
                "Send failed: ${e.message}"
            }
            toast(app, message)
        }
    }

    private fun toast(context: Context, message: String) {
        Handler(Looper.getMainLooper()).post {
            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
        }
    }
}