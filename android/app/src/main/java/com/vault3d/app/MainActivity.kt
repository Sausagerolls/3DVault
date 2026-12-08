package com.vault3d.app

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.vault3d.app.prints.PrintNotifier
import com.vault3d.app.ui.LoginScreen
import com.vault3d.app.ui.MainScreen
import com.vault3d.app.ui.VaultTheme

class MainActivity : ComponentActivity() {
    /** A screen to open, from a notification tap. */
    private var openRequest by mutableStateOf<String?>(null)

    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        openRequest = intent.getStringExtra(EXTRA_OPEN)
        val vault = (application as VaultApp).vault

        setContent {
            val appearance by vault.prefs.appearance.collectAsStateWithLifecycle()
            val session by vault.session.collectAsStateWithLifecycle()
            VaultTheme(appearance) {
                if (session == null) {
                    LoginScreen(vault)
                } else {
                    // Asked once signed in, when there's something to notify about.
                    LaunchedEffect(Unit) {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                    }
                    // Keep the print notifications current while the app is on screen.
                    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
                    LaunchedEffect(lifecycle) {
                        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
                            while (true) {
                                PrintNotifier.syncSoon(this@MainActivity, vault)
                                kotlinx.coroutines.delay(30_000)
                            }
                        }
                    }
                    MainScreen(vault, openRequest) { openRequest = null }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openRequest = intent.getStringExtra(EXTRA_OPEN)
    }

    companion object {
        const val EXTRA_OPEN = "open"
    }
}
