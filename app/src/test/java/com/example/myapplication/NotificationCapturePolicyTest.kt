package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class NotificationCapturePolicyTest {
    @Test
    fun blocksCaptureUntilRequiredSetupExists() {
        assertEquals(
            "setup_identity_missing",
            NotificationCapturePolicy.setupBlockReason(false, false, emptyList(), emptyList())
        )
        assertEquals(
            "setup_consent_missing",
            NotificationCapturePolicy.setupBlockReason(true, false, listOf("group"), listOf("dispatcher"))
        )
        assertEquals(
            "setup_group_missing",
            NotificationCapturePolicy.setupBlockReason(true, true, emptyList(), listOf("dispatcher"))
        )
    }

    @Test
    fun admitsCaptureAfterRequiredSetupExists() {
        assertNull(
            NotificationCapturePolicy.setupBlockReason(
                isClientIdentityReady = true,
                hasAcceptedConsent = true,
                monitoredGroups = listOf("group"),
                allowedDispatchers = listOf("dispatcher")
            )
        )
    }

    @Test
    fun admitsCaptureWithoutDispatcherWhitelist() {
        assertNull(
            NotificationCapturePolicy.setupBlockReason(
                isClientIdentityReady = true,
                hasAcceptedConsent = true,
                monitoredGroups = listOf("group"),
                allowedDispatchers = emptyList()
            )
        )
    }
}
