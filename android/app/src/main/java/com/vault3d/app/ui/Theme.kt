package com.vault3d.app.ui

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import com.vault3d.app.data.Appearance

val VaultOrange = Color(0xFFF08C3A)

private val Dark = darkColorScheme(
    primary = VaultOrange,
    onPrimary = Color(0xFF1A0F05),
    primaryContainer = Color(0xFF5A3210),
    onPrimaryContainer = Color(0xFFFFDCC2),
    secondary = Color(0xFFE0BFA6),
    background = Color(0xFF121216),
    surface = Color(0xFF121216),
    surfaceContainer = Color(0xFF1E1E25),
    surfaceContainerHigh = Color(0xFF26262E),
    surfaceContainerLow = Color(0xFF1A1A20),
    error = Color(0xFFEF5B5B),
)

private val Light = lightColorScheme(
    primary = Color(0xFFC9620F),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFFFDCC2),
    onPrimaryContainer = Color(0xFF331200),
    background = Color(0xFFF6F6F8),
    surface = Color(0xFFF6F6F8),
    error = Color(0xFFC62828),
)

/**
 * The 3DVault orange by default. On Android 12 and later the phone's own wallpaper colours
 * (Material You) are used instead, as other apps on the phone do.
 */
@Composable
fun VaultTheme(appearance: Appearance, content: @Composable () -> Unit) {
    val dark = when (appearance) {
        Appearance.System -> isSystemInDarkTheme()
        Appearance.Light -> false
        Appearance.Dark -> true
    }
    val context = LocalContext.current
    val scheme = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S -> if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        dark -> Dark
        else -> Light
    }
    MaterialTheme(colorScheme = scheme, content = content)
}
