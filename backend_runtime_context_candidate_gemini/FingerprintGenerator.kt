package com.robotaxi.eventsourcing

import java.security.MessageDigest

/**
 * Interface for generating stable order fingerprints.
 */
interface FingerprintGenerator {
    /**
     * Generates a stable fingerprint based on the provided order details.
     * Guaranteed to return the same output for the same input values.
     */
    fun generate(groupId: String, pickup: String, dropoff: String?): String
}

/**
 * Standard implementation of [FingerprintGenerator].
 * Normalizes input by removing whitespace and punctuation before hashing.
 */
class DefaultFingerprintGenerator : FingerprintGenerator {
    override fun generate(groupId: String, pickup: String, dropoff: String?): String {
        val normalizedPickup = pickup.normalize()
        val normalizedDropoff = dropoff?.normalize() ?: ""
        
        val rawString = "${groupId}|${normalizedPickup}|${normalizedDropoff}"
        
        return MessageDigest.getInstance("SHA-256")
            .digest(rawString.toByteArray())
            .joinToString("") { "%02x".format(it) }
    }

    private fun String.normalize(): String {
        // Remove all whitespace and common punctuation, convert to lowercase for stability
        return this.replace(Regex("[\\s\\p{Punct}]+"), "").lowercase()
    }
}
