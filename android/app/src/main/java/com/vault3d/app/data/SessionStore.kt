package com.vault3d.app.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.vault3d.app.api.VaultJson
import com.vault3d.app.api.VaultUser
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Session(val server: String, val token: String, val user: VaultUser)

/**
 * The signed-in server, user and device token. The token is encrypted with a key that lives in
 * the Android Keystore and never leaves it, the counterpart of the iOS keychain.
 */
class SessionStore(context: Context) {
    private val prefs = context.getSharedPreferences("session", Context.MODE_PRIVATE)

    fun load(): Session? {
        val server = prefs.getString("server", null) ?: return null
        val token = prefs.getString("token", null)?.let(TokenCipher::decrypt) ?: return null
        val user = prefs.getString("user", null)?.let { runCatching { VaultJson.decodeFromString(VaultUser.serializer(), it) }.getOrNull() } ?: return null
        return Session(server, token, user)
    }

    fun save(s: Session) {
        prefs.edit()
            .putString("server", s.server)
            .putString("token", TokenCipher.encrypt(s.token))
            .putString("user", VaultJson.encodeToString(VaultUser.serializer(), s.user))
            .apply()
    }

    /** Signing out keeps the server address so signing in again is quicker. */
    fun clear() {
        prefs.edit().remove("token").remove("user").apply()
    }

    val lastServer: String? get() = prefs.getString("server", null)
}

private object TokenCipher {
    private const val ALIAS = "3dvault-token"
    private const val TRANSFORM = "AES/GCM/NoPadding"

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return gen.generateKey()
    }

    fun encrypt(plain: String): String {
        val c = Cipher.getInstance(TRANSFORM)
        c.init(Cipher.ENCRYPT_MODE, key())
        return Base64.encodeToString(c.iv + c.doFinal(plain.toByteArray()), Base64.NO_WRAP)
    }

    fun decrypt(stored: String): String? = runCatching {
        val b = Base64.decode(stored, Base64.NO_WRAP)
        val c = Cipher.getInstance(TRANSFORM)
        c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, b, 0, 12))
        String(c.doFinal(b, 12, b.size - 12))
    }.getOrNull()
}
