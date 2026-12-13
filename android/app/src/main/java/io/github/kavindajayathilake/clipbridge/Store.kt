package io.github.kavindajayathilake.clipbridge

import android.content.Context

object Store {

    fun saveServer(c: Context, server: String) {
        prefs(c).edit().putString("server", server).apply()
    }
    private fun prefs(c: Context) =
        c.getSharedPreferences("clipbridge", Context.MODE_PRIVATE)

    fun save(c: Context, server: String, token: String) {
        prefs(c).edit().putString("server", server).putString("token", token).apply()
    }

    fun saveCa(c: Context, pem: String) {
        prefs(c).edit().putString("ca", pem).apply()
        Trust.setCa(pem)
    }

    fun clear(c: Context) {
        prefs(c).edit().clear().apply()
        Trust.setCa(null)
        Trust.expectedName = null
    }

    fun saveName(c: Context, name: String?) {
        val value = name?.takeIf { it.isNotBlank() }
        prefs(c).edit().apply {
            if (value == null) remove("name") else putString("name", value)
        }.apply()
        Trust.expectedName = value
    }

    fun serverName(c: Context): String? = prefs(c).getString("name", null)

    fun ca(c: Context): String? = prefs(c).getString("ca", null)
    fun server(c: Context): String? = prefs(c).getString("server", null)
    fun token(c: Context): String? = prefs(c).getString("token", null)
}