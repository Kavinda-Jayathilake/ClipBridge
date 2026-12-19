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

    // The "welcome" screen is shown only once. This flag lives in its own file so that
    // Forget / clear() above does not erase it.
    private fun uiPrefs(c: Context) =
        c.getSharedPreferences("clipbridge_ui", Context.MODE_PRIVATE)

    fun welcomed(c: Context): Boolean = uiPrefs(c).getBoolean("welcomed", false)

    fun setWelcomed(c: Context) {
        uiPrefs(c).edit().putBoolean("welcomed", true).apply()
    }

    fun serverName(c: Context): String? = prefs(c).getString("name", null)

    fun ca(c: Context): String? = prefs(c).getString("ca", null)
    fun server(c: Context): String? = prefs(c).getString("server", null)
    fun token(c: Context): String? = prefs(c).getString("token", null)
}