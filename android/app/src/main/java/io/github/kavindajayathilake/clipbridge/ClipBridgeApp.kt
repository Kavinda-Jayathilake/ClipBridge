package io.github.kavindajayathilake.clipbridge

import android.app.Application

class ClipBridgeApp : Application() {
    override fun onCreate() {
        super.onCreate()
        try {
            Trust.setCa(Store.ca(this))
        } catch (e: Exception) {
            Trust.setCa(null)
        }
        Trust.expectedName = Store.serverName(this)
    }
}