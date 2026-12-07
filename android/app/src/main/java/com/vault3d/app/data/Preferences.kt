package com.vault3d.app.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

enum class Appearance(val label: String) { System("System"), Light("Light"), Dark("Dark") }

/** App settings kept on the device. */
class Preferences(context: Context) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    private val _appearance = MutableStateFlow(Appearance.entries.getOrElse(prefs.getInt("appearance", 0)) { Appearance.System })
    val appearance: StateFlow<Appearance> = _appearance
    fun setAppearance(a: Appearance) {
        prefs.edit().putInt("appearance", a.ordinal).apply()
        _appearance.value = a
    }

    private val _autoUpdate = MutableStateFlow(prefs.getBoolean("auto_update", true))
    val autoUpdate: StateFlow<Boolean> = _autoUpdate
    fun setAutoUpdate(on: Boolean) {
        prefs.edit().putBoolean("auto_update", on).apply()
        _autoUpdate.value = on
    }

    private val _betaUpdates = MutableStateFlow(prefs.getBoolean("beta_updates", false))
    val betaUpdates: StateFlow<Boolean> = _betaUpdates
    fun setBetaUpdates(on: Boolean) {
        prefs.edit().putBoolean("beta_updates", on).apply()
        _betaUpdates.value = on
    }

    /** The newest version already announced in a notification, so each is announced once. */
    var notifiedVersion: String?
        get() = prefs.getString("notified_version", null)
        set(v) = prefs.edit().putString("notified_version", v).apply()

    var sort: String
        get() = prefs.getString("sort", "new") ?: "new"
        set(v) = prefs.edit().putString("sort", v).apply()
}
