package io.github.kavindajayathilake.clipbridge

import android.content.Context

object Store {
    private fun prefs(c: Context) =
        c.getSharedPreferences("clipbridge", Context.MODE_PRIVATE)

    fun save(c: Context, server: String, token: String) {
        prefs(c).edit().putString("server", server).putString("token", token).apply()
    }

    fun server(c: Context): String? = prefs(c).getString("server", null)
    fun token(c: Context): String? = prefs(c).getString("token", null)
    fun clear(c: Context) { prefs(c).edit().clear().apply() }
}