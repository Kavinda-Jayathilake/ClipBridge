package io.github.kavindajayathilake.clipbridge

import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject
import java.io.File
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection

const val MAX_IMAGE_BYTES = 10L * 1024 * 1024

object Api {
    private fun open(url: String, method: String, pinned: Boolean = true): HttpURLConnection {
        val c = URL(url).openConnection() as HttpURLConnection
        if (pinned) {
            val ctx = Trust.pinnedContext()
                ?: throw Exception("No trusted CA yet: fetch and trust it first")
            val https = c as? HttpsURLConnection
            https?.sslSocketFactory = ctx.socketFactory
            Trust.hostnameVerifier()?.let { https?.hostnameVerifier = it }
        }
        c.requestMethod = method
        c.connectTimeout = 5000
        c.readTimeout = 5000
        return c
    }

    /** Downloads the CA's public certificate WITHOUT verifying the server. */
    fun fetchCa(server: String): String {
        if (!server.trim().startsWith("https://")) throw Exception("The address must start with https://")
        val c = open(server.trim().trimEnd('/') + "/api/v1/ca", "GET", pinned = false) as HttpsURLConnection
        try {
            c.sslSocketFactory = Trust.insecureContext().socketFactory
            // The laptop's address may have changed since its certificate was made, so the
            // address is not checked here. Nothing secret is sent, and the user checks the
            // certificate's fingerprint afterwards, which is what proves it is the right laptop.
            c.hostnameVerifier = HostnameVerifier { _, _ -> true }
            if (c.responseCode !in 200..299) throw Exception("Server answered HTTP ${c.responseCode}")
            val bytes = c.inputStream.use { it.readNBytes(20001) }
            if (bytes.size > 20000) throw Exception("Certificate is unexpectedly large")
            val pem = String(bytes)
            Trust.parseCa(pem) // throws if it is not a valid CA certificate
            return pem
        } finally {
            c.disconnect()
        }
    }

    fun downloadImage(server: String, token: String, seq: Long, dest: File) {
        val c = open(server.trimEnd('/') + "/api/v1/history/$seq/content", "GET")
        try {
            c.readTimeout = 30000
            c.setRequestProperty("Authorization", "Bearer $token")
            if (c.responseCode == 401) throw UnauthorizedException()
            if (c.responseCode !in 200..299) throw Exception("Server answered HTTP ${c.responseCode}")
            var total = 0L
            c.inputStream.use { input ->
                dest.outputStream().use { out ->
                    val buf = ByteArray(8192)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        total += n
                        if (total > MAX_IMAGE_BYTES) throw Exception("Image is over the 10 MB limit")
                        out.write(buf, 0, n)
                    }
                }
            }
        } catch (e: Exception) {
            dest.delete()
            throw e
        } finally {
            c.disconnect()
        }
    }

    fun sendImage(server: String, token: String, file: File, mime: String) {
        val c = open(server.trimEnd('/') + "/api/v1/image", "POST")
        try {
            c.readTimeout = 30000
            c.doOutput = true
            c.setFixedLengthStreamingMode(file.length())
            c.setRequestProperty("Content-Type", mime)
            c.setRequestProperty("Authorization", "Bearer $token")
            file.inputStream().use { input ->
                c.outputStream.use { out -> input.copyTo(out) }
            }
            when (c.responseCode) {
                401 -> throw UnauthorizedException()
                413 -> throw Exception("Image too large for the server (10 MB, 40 megapixels)")
                415 -> throw Exception("Not a supported image (PNG, JPEG, WebP or GIF)")
                !in 200..299 -> throw Exception("Server answered HTTP ${c.responseCode}")
            }
        } finally {
            c.disconnect()
        }
    }

    /** Returns the new token, or throws with a readable message. */
    fun pair(server: String, code: String, deviceName: String): String {
        val c = open(server.trimEnd('/') + "/api/v1/devices/pair", "POST")
        try {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            val body = JSONObject()
                .put("code", code)
                .put("device_name", deviceName)
                .toString()
            c.outputStream.use { it.write(body.toByteArray()) }
            if (c.responseCode == 401) throw Exception("Wrong or expired code")
            if (c.responseCode !in 200..299) throw Exception("Server answered HTTP ${c.responseCode}")
            val text = c.inputStream.bufferedReader().use { it.readText() }
            return JSONObject(text).getString("token")
        } finally {
            c.disconnect()
        }
    }

    fun forget(server: String, token: String) {
        val c = open(server.trimEnd('/') + "/api/v1/devices/me", "DELETE")
        try {
            c.setRequestProperty("Authorization", "Bearer $token")
            c.responseCode
        } finally {
            c.disconnect()
        }
    }

    fun latest(server: String, token: String): Latest {
        val c = open(server.trimEnd('/') + "/api/v1/latest", "GET")
        try {
            c.setRequestProperty("Authorization", "Bearer $token")
            if (c.responseCode == 401) throw UnauthorizedException()
            if (c.responseCode !in 200..299) throw Exception("Server answered HTTP ${c.responseCode}")
            val j = JSONObject(c.inputStream.bufferedReader().use { it.readText() })
            return Latest(
                j.optLong("seq"),
                j.optString("kind", "text"),
                j.optString("text", ""),
                j.optLong("size"),
                j.optString("mime", ""),
                j.optString("sha256", "")
            )
        } finally {
            c.disconnect()
        }
    }

    fun sendText(server: String, token: String, text: String) {
        val c = open(server.trimEnd('/') + "/api/v1/text", "POST")
        try {
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.setRequestProperty("Authorization", "Bearer $token")
            val body = JSONObject().put("text", text).toString()
            c.outputStream.use { it.write(body.toByteArray()) }
            when (c.responseCode) {
                401 -> throw UnauthorizedException()
                413 -> throw Exception("Text too long (limit is 100,000 characters)")
                !in 200..299 -> throw Exception("Server answered HTTP ${c.responseCode}")
            }
        } finally {
            c.disconnect()
        }
    }
}

data class Latest(
    val seq: Long,
    val kind: String,
    val text: String,
    val size: Long,
    val mime: String = "",
    val sha256: String = ""
)
class UnauthorizedException :
    Exception("This tablet is no longer paired (the server rejected its token)")