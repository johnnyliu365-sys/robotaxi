package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationNoisePolicyCarCardTest {
    @Test
    fun dropsDecoratedDriverCardWithDriverAndNumberBeforeDispatcherWhitelist() {
        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = "━━  ༒ E.D ✘ D.H ༒ ━━    ༺🌈天天&淡海🌊༻ ＋\u99D5\u99DB：輕鬆小品 ＋\u7DE8\u865F：D",
                groupName = "🌈E.D天天 & D.H淡海🌊 & TR🎡主群",
                dispatcher = "😈輕鬆小品😈",
                monitoredGroups = listOf("🌈E.D天天 & D.H淡海🌊 & TR🎡主群")
            )
        )
    }

    @Test
    fun dropsFleetDriverCardWithNumberNameAndVehicleModelBeforeDispatcherWhitelist() {
        val raw = "\u98DB\u4F86\u767C \u53F8\u6A5F\n" +
            "\u7DE8\u865F\uFF1A114\n" +
            "\u540D\u7A31\uFF1AJacky\n" +
            "\u8ECA\u6B3E\uFF1AOctavia com"

        assertTrue(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = raw,
                groupName = "\u98DB\u4F86\u767C\u8ECA\u968A \u56B4\u7981\u804A\u5929",
                dispatcher = "Jacky",
                monitoredGroups = listOf("\u98DB\u4F86\u767C\u8ECA\u968A \u56B4\u7981\u804A\u5929")
            )
        )
    }

    @Test
    fun keepsRealMwOrderWithLineNameAndPickupDestinationFields() {
        assertFalse(
            NotificationNoisePolicy.isPreAdmissionNoise(
                rawText = "MW市區單\nLine名字：謝典臻\n時間：現在\n上車：臺北市中山區中山北路二段45巷35號\n目地：新北市板橋區國慶路203號",
                groupName = "MW主群派單",
                dispatcher = "ZHEN",
                monitoredGroups = listOf("MW主群派單")
            )
        )
    }
}
