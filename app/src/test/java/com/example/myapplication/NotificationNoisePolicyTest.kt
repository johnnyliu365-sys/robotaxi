package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationNoisePolicyTest {
    private val group = "【主】MG&MD 🈲聊"
    private val dispatcher = "✈️🔛🚕阿布🧸機場接送🈺㋡"
    private val monitored = listOf(group)

    @Test
    fun dropsLineMediaNoticeBeforeDispatcherWhitelist() {
        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = "✈️🔛🚕阿布🧸機場接送🈺㋡傳送了照片。",
                groupName = group,
                dispatcher = dispatcher,
                monitoredGroups = monitored
            )
        )
    }

    @Test
    fun dropsIdentityOnlyCollapsedSummaryBeforeDispatcherWhitelist() {
        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = "【主】MG&MD 🈲聊：✈️🔛🚕阿布🧸機場接送🈺㋡",
                groupName = group,
                dispatcher = dispatcher,
                monitoredGroups = monitored
            )
        )
    }

    @Test
    fun keepsRealOrderText() {
        assertFalse(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = "MW市區單\n上車●京站時尚廣場\n目地：長安街331巷48號",
                groupName = group,
                dispatcher = "建豐",
                monitoredGroups = monitored
            )
        )
    }

    @Test
    fun dropsCopiedMwOrderDriverReportWithTrailingMentionBeforeWhitelist() {
        val raw = "MW市區單 ————————— Line名字：Cindy 時間：22:25 " +
            "上車●松仁路97號一蘭拉麵圓環 目地：桃園 日期：今天 備註： ————————— @Aurora"

        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "🈲MW主群派單🈲聊天收回訊息",
                dispatcher = "叮叮",
                monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
            )
        )
    }

    @Test
    fun dropsCopiedMwOrderDriverReportWithLeadingMentionBeforeWhitelist() {
        val raw = "@Aurora\nMW市區單\nLine名字：Cindy\n時間：22:25\n" +
            "上車●松仁路97號一蘭拉麵圓環\n目地：桃園\n日期：今天\n備註："

        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "🈲MW主群派單🈲聊天收回訊息",
                dispatcher = "叮叮",
                monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
            )
        )
    }

    @Test
    fun dropsFlattenedCopiedMwPickupOnlyDriverReportWithSingleCharMentionBeforeWhitelist() {
        val raw = "@昕  MW市區單 ————————— Line名字：肉丸 時間：現在 上車●板橋區四川路一段33號"

        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "🈲MW主群派單🈲聊天收回訊息",
                dispatcher = "周Sir",
                monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
            )
        )
    }

    @Test
    fun keepsNormalMwPickupOnlyOrderWithoutExternalMention() {
        val raw = "MW市區單 ————————— Line名字：肉丸 時間：現在 上車●板橋區四川路一段33號"

        assertFalse(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "🈲MW主群派單🈲聊天收回訊息",
                dispatcher = "Aurora",
                monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
            )
        )
    }

    @Test
    fun classifiesNonWhitelistMwPickupOnlySnippetAsSuppressedTruncatedDriverReport() {
        val raw = "MW市區單 ————————— Line名字：林宜蓉 時間：等一下4:10 上車：泰山區明志路一段3"

        assertTrue(
            NotificationNoisePolicy.isMwCopiedOrderSuspectedTruncatedDriverReport(raw)
        )
    }

    @Test
    fun doesNotSuppressCompleteMwOrderWhenDispatcherMayHaveRenamed() {
        val raw = "MW市區單 ————————— Line名字：林宜蓉 時間：等一下4:10 " +
            "上車：泰山區明志路一段33號 目地：板橋"

        assertFalse(
            NotificationNoisePolicy.isMwCopiedOrderSuspectedTruncatedDriverReport(raw)
        )
    }

    @Test
    fun keepsNormalMwOrderEvenWhenCustomerLineNameContainsAtSign() {
        val raw = "MW市區單\nLine名字：@Cindy\n時間：22:25\n" +
            "上車●松仁路97號一蘭拉麵圓環\n目地：桃園\n日期：今天\n備註："

        assertFalse(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "🈲MW主群派單🈲聊天收回訊息",
                dispatcher = "Aurora",
                monitoredGroups = listOf("🈲MW主群派單🈲聊天收回訊息")
            )
        )
    }
}
