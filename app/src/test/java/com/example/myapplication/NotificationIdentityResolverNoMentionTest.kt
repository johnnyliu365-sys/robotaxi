package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationIdentityResolverNoMentionTest {
    @Test
    fun detectsMwNoMentionOnlyFromConfiguredDispatchGroup() {
        val configured = listOf("🈲MW主群派單🈲聊天收回訊息")

        assertTrue(
            NotificationIdentityResolver.isConfiguredMwNoMentionGroup(
                "MW主群派單",
                configured
            )
        )
        assertFalse(
            NotificationIdentityResolver.isConfiguredMwNoMentionGroup(
                "MWave司機測試群",
                configured
            )
        )
        assertFalse(
            NotificationIdentityResolver.isConfiguredMwNoMentionGroup(
                "MW主群派單",
                listOf("MWave司機測試群")
            )
        )
    }
}
