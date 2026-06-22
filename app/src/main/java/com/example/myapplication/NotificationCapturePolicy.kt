package com.example.myapplication

internal object NotificationCapturePolicy {
    fun setupBlockReason(
        isClientIdentityReady: Boolean,
        hasAcceptedConsent: Boolean,
        monitoredGroups: List<String>,
        allowedDispatchers: List<String>
    ): String? {
        if (!isClientIdentityReady) return "setup_identity_missing"
        if (!hasAcceptedConsent) return "setup_consent_missing"
        if (monitoredGroups.none { it.isNotBlank() }) return "setup_group_missing"
        return null
    }
}
