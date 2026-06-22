package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationIdentityResolverTest {
    private val monitoredGroups = listOf("【主】MG&MD 🈲聊")

    @Test
    fun resolvesNormalConversationNotification() {
        val identity = NotificationIdentityResolver.resolve(
            title = "【主】MG&MD 🈲聊：小伊",
            conversationTitle = "【主】MG&MD 🈲聊",
            subText = "【主】MG&MD 🈲聊",
            monitoredGroups = monitoredGroups
        )

        assertEquals("【主】MG&MD 🈲聊", identity.groupName)
        assertEquals("小伊", identity.dispatcher)
    }

    @Test
    fun resolvesCollapsedNotificationUsingSubTextGroup() {
        val identity = NotificationIdentityResolver.resolve(
            title = "小伊",
            conversationTitle = "",
            subText = "【主】MG&MD 🈲聊",
            monitoredGroups = monitoredGroups
        )

        assertEquals("【主】MG&MD 🈲聊", identity.groupName)
        assertEquals("小伊", identity.dispatcher)
    }

    @Test
    fun usesCollapsedSubTextAsFallbackWhenNoGroupsAreConfigured() {
        val identity = NotificationIdentityResolver.resolve(
            title = "dispatcher",
            conversationTitle = "",
            subText = "configured group title",
            monitoredGroups = emptyList()
        )

        assertEquals("configured group title", identity.groupName)
        assertEquals("dispatcher", identity.dispatcher)
    }

    @Test
    fun matchesConfiguredGroupWhenLineTitleDropsSuffix() {
        val identity = NotificationIdentityResolver.resolve(
            title = "🈲MW主群派單🈲：小伊",
            conversationTitle = "🈲MW主群派單🈲",
            subText = "🈲MW主群派單🈲",
            monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
        )

        assertEquals("🈲MW主群派單🈲", identity.groupName)
        assertEquals("小伊", identity.dispatcher)
    }

    @Test
    fun resolvesDispatcherFromTickerWhenCollapsedTitleIsOnlyGroupName() {
        val identity = NotificationIdentityResolver.resolve(
            title = "🈲MW主群派單🈲",
            conversationTitle = "🈲MW主群派單🈲",
            subText = "🈲MW主群派單🈲",
            tickerText = "小伊 : MW市區單\n上車●板橋文化路二段385之7號",
            monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
        )

        assertEquals("🈲MW主群派單🈲", identity.groupName)
        assertEquals("小伊", identity.dispatcher)
    }

    @Test
    fun resolvesCollapsedDriverReplyGroupFromTickerText() {
        val group = "MW\u4e3b\u7fa4\u6d3e\u55ae\u804a\u5929\u6536\u56de\u8a0a\u606f"
        val identity = NotificationIdentityResolver.resolve(
            title = "\u963f\u4fe1",
            conversationTitle = "",
            subText = "",
            tickerText = "$group: \u963f\u4fe1: \u9577\u5b8910",
            monitoredGroups = listOf(group)
        )

        assertEquals(group, identity.groupName)
        assertEquals("\u963f\u4fe1", identity.dispatcher)
    }

    @Test
    fun matchesForbiddenEmojiGroupWhenConfiguredWithChineseForbiddenText() {
        assertTrue(
            NotificationIdentityResolver.matchesConfiguredGroup(
                "H.H\uD83D\uDC7B\u512a\u8cea\u8eca\u968a\uD83C\uDE32\u804a",
                "H.H\uD83D\uDC7B\u512a\u8cea\u8eca\u968a\u7981\u804a"
            )
        )
    }
}
