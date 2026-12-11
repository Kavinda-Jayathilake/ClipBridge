package io.github.kavindajayathilake.clipbridge

import android.content.ClipboardManager
import android.content.Context
import android.widget.Toast
import androidx.activity.ComponentActivity

class QuickSendActivity : ComponentActivity() {
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus) return
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val clip = cm.primaryClip
        val text = if (clip == null || clip.itemCount == 0) {
            "(could not read)"
        } else {
            clip.getItemAt(0).coerceToText(this).toString().take(60)
        }
        Toast.makeText(this, "Read: $text", Toast.LENGTH_LONG).show()
        finish()
    }
}