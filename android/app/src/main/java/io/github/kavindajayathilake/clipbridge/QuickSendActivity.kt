package io.github.kavindajayathilake.clipbridge

import android.content.ClipboardManager
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.activity.ComponentActivity
import java.io.File
import java.security.MessageDigest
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
        val server = Store.server(app)
        val token = Store.token(app)
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val desc = cm.primaryClipDescription
        val clip = cm.primaryClip
        val item = if (clip != null && clip.itemCount > 0) clip.getItemAt(0) else null

        if (server == null || token == null) {
            finish()
            toast(app, "ClipBridge is not paired")
            return
        }

        val uri = item?.uri
        if (item != null && desc?.hasMimeType("text/*") == true) {
            val text = item.coerceToText(this).toString()
            finish()
            if (text.isEmpty()) {
                toast(app, "The clipboard is empty")
                return
            }
            CoroutineScope(Dispatchers.IO).launch { sendText(app, server, token, text) }
        } else if (uri != null && desc?.hasMimeType("image/*") == true) {
            // Keep this window open until the image is copied: we only have
            // permission to read it while we have the clipboard.
            CoroutineScope(Dispatchers.IO).launch { sendImage(app, server, token, uri) }
        } else {
            finish()
            toast(app, "The clipboard is empty or is not text or an image")
        }
    }

    private fun sendText(app: Context, server: String, token: String, text: String) {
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

    private fun sendImage(app: Context, server: String, token: String, uri: Uri) {
        val dir = File(app.cacheDir, "upload").apply { mkdirs() }
        val file = File(dir, "outgoing.tmp")
        val message = try {
            val mime = app.contentResolver.getType(uri) ?: "application/octet-stream"
            val hash = copyLimited(app, uri, file)
            runOnUiThread { finish() } // copied; the transparent window can go
            SyncState.lastSentImage = hash
            Api.sendImage(server, token, file, mime)
            "Image sent to laptop"
        } catch (e: Exception) {
            SyncState.lastSentImage = null
            runOnUiThread { finish() }
            "Send failed: ${e.message}"
        } finally {
            file.delete()
        }
        toast(app, message)
    }

    /** Copies the image into dest (max 10 MB) and returns its SHA-256 as hex. */
    private fun copyLimited(context: Context, uri: Uri, dest: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        var total = 0L
        val input = context.contentResolver.openInputStream(uri)
            ?: throw Exception("Could not open the image")
        input.use { ins ->
            dest.outputStream().use { out ->
                val buf = ByteArray(8192)
                while (true) {
                    val n = ins.read(buf)
                    if (n < 0) break
                    total += n
                    if (total > MAX_IMAGE_BYTES) throw Exception("Image is over the 10 MB limit")
                    digest.update(buf, 0, n)
                    out.write(buf, 0, n)
                }
            }
        }
        if (total == 0L) throw Exception("The image is empty")
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun toast(context: Context, message: String) {
        Handler(Looper.getMainLooper()).post {
            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
        }
    }
}