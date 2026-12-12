package io.github.kavindajayathilake.clipbridge

import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject

object Api {
    private fun open(url: String, method: String): HttpURLConnection {
        val c = URL(url).openConnection() as HttpURLConnection
        c.requestMethod = method
        c.connectTimeout = 5000
        c.readTimeout = 5000
        return c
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
                j.optLong("size")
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

data class Latest(val seq: Long, val kind: String, val text: String, val size: Long)

class UnauthorizedException :
    Exception("This tablet is no longer paired (the server rejected its token)")