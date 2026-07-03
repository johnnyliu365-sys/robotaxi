package com.example.myapplication

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

object SecurePrefs {
    const val AUTH = "a"
    const val DEVICE = "d"
    const val MAPS = "m"

    private const val PREFIX = "s."
    private const val ALIAS = "rtx_local_v1"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val TAG_BITS = 128
    private const val IV_BYTES = 12

    fun getString(
        context: Context,
        prefs: SharedPreferences,
        key: String,
        legacyKey: String,
        defaultValue: String = ""
    ): String {
        val encrypted = prefs.getString(PREFIX + key, null)
        val decrypted = encrypted?.let { decrypt(it) }
        if (decrypted != null) return decrypted

        val legacy = prefs.getString(legacyKey, null)
        if (!legacy.isNullOrEmpty()) {
            putString(context, prefs, key, legacy)
            prefs.edit().remove(legacyKey).apply()
            return legacy
        }
        return defaultValue
    }

    fun putString(context: Context, prefs: SharedPreferences, key: String, value: String): Boolean {
        val encrypted = encrypt(value) ?: return false
        prefs.edit().putString(PREFIX + key, encrypted).apply()
        return true
    }

    private fun encrypt(value: String): String? {
        return runCatching {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, secretKey())
            val cipherText = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
            val combined = cipher.iv + cipherText
            Base64.encodeToString(combined, Base64.NO_WRAP)
        }.getOrNull()
    }

    private fun decrypt(value: String): String? {
        return runCatching {
            val combined = Base64.decode(value, Base64.NO_WRAP)
            if (combined.size <= IV_BYTES) return@runCatching null
            val iv = combined.copyOfRange(0, IV_BYTES)
            val cipherText = combined.copyOfRange(IV_BYTES, combined.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(TAG_BITS, iv))
            cipher.doFinal(cipherText).toString(Charsets.UTF_8)
        }.getOrNull()
    }

    private fun secretKey(): SecretKey {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = keyStore.getKey(ALIAS, null) as? SecretKey
        if (existing != null) return existing

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        val spec = KeyGenParameterSpec.Builder(
            ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true)
            .build()
        generator.init(spec)
        return generator.generateKey()
    }
}
