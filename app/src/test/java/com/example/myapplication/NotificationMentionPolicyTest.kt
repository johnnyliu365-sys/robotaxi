package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationMentionPolicyTest {
    @Test
    fun requiresExplicitAtMentionForUserTag() {
        assertTrue(NotificationMentionPolicy.isUserTagMention("@Johnny 桃園準", "Johnny"))
        assertTrue(NotificationMentionPolicy.isUserTagMention("＠Johnny 桃園準", "Johnny"))
        assertTrue(NotificationMentionPolicy.isUserTagMention("@Johnny 桃園準", "@Johnny"))

        assertFalse(NotificationMentionPolicy.isUserTagMention("Johnny 車卡資料", "Johnny"))
        assertFalse(NotificationMentionPolicy.isUserTagMention("派單員 Johnny 說明", "Johnny"))
        assertFalse(NotificationMentionPolicy.isUserTagMention("@Johnny桃園準", "Johnny"))
    }
}
