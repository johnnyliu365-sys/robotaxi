package com.example.myapplication

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import java.security.MessageDigest
import java.util.Locale
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

data class ClientIntegritySnapshot(
    val packageName: String,
    val certSha256: String,
    val status: String
)

object SecurityPolicy {
    private val stringKey = intArrayOf(0x31, 0x56, 0x2A, 0x6D, 0x13, 0x5C, 0x78, 0x09, 0x41, 0x22, 0x7E)

    fun buildString(encodedHex: String): String {
        if (encodedHex.isBlank()) return ""
        val bytes = runCatching {
            encodedHex.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        }.getOrDefault(ByteArray(0))
        if (bytes.isEmpty()) return ""
        val decoded = ByteArray(bytes.size)
        for (i in bytes.indices) {
            decoded[i] = ((bytes[i].toInt() xor stringKey[i % stringKey.size]) and 0xff).toByte()
        }
        return decoded.toString(Charsets.UTF_8)
    }

    fun expectedReleaseCertSha256(): String {
        return normalizeSha256(buildString(BuildConfig.ROBOTAXI_EXPECTED_CERT_SHA256_X))
    }

    fun snapshot(context: Context): ClientIntegritySnapshot {
        val packageName = context.packageName.orEmpty()
        val certSha256 = firstSigningCertificateSha256(context)
        val expectedPackage = BuildConfig.APPLICATION_ID
        val expectedCert = expectedReleaseCertSha256()
        val status = when {
            packageName != expectedPackage -> "PACKAGE_MISMATCH"
            BuildConfig.BUILD_TYPE == "release" && expectedCert.isNotBlank() && certSha256 != expectedCert -> "CERT_MISMATCH"
            BuildConfig.BUILD_TYPE == "release" && expectedCert.isBlank() -> "CERT_EXPECTATION_MISSING"
            else -> "OK"
        }
        return ClientIntegritySnapshot(
            packageName = packageName,
            certSha256 = certSha256,
            status = status
        )
    }

    fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return digest.joinToString("") { "%02X".format(it) }
    }

    fun requestSignature(
        authCode: String,
        deviceUid: String,
        appCertSha256: String,
        method: String,
        pathAndQuery: String,
        timestampMs: String,
        nonce: String,
        bodyHash: String
    ): String {
        val normalizedCert = normalizeSha256(appCertSha256)
        val key = listOf(
            authCode.trim().uppercase(Locale.ROOT),
            deviceUid.trim(),
            normalizedCert
        ).joinToString(":")
        val canonical = listOf(
            method.trim().uppercase(Locale.ROOT),
            pathAndQuery.ifBlank { "/" },
            timestampMs.trim(),
            nonce.trim(),
            bodyHash.trim().uppercase(Locale.ROOT),
            normalizedCert
        ).joinToString("\n")
        return hmacSha256Hex(key, canonical)
    }

    @Suppress("DEPRECATION")
    private fun firstSigningCertificateSha256(context: Context): String {
        return runCatching {
            val packageInfo = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
            } else {
                context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_SIGNATURES)
            }

            val signatures = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                val signingInfo = packageInfo.signingInfo
                if (signingInfo?.hasMultipleSigners() == true) {
                    signingInfo.apkContentsSigners
                } else {
                    signingInfo?.signingCertificateHistory
                }
            } else {
                packageInfo.signatures
            }

            val signatureBytes = signatures?.firstOrNull()?.toByteArray() ?: return ""
            val digest = MessageDigest.getInstance("SHA-256").digest(signatureBytes)
            digest.joinToString("") { "%02X".format(it) }
        }.getOrDefault("")
    }

    private fun hmacSha256Hex(key: String, value: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return mac.doFinal(value.toByteArray(Charsets.UTF_8)).joinToString("") { "%02X".format(it) }
    }

    private fun normalizeSha256(value: String): String {
        return value.trim()
            .replace(":", "")
            .replace(" ", "")
            .uppercase(Locale.ROOT)
    }
}
