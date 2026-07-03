package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class OrderParserReservationRegressionTest {
    @Test
    fun parsesCompactTimeReservationWithArrowIntermediateWithoutSplitRisk() {
        val results = OrderParser.parseNotificationMessage(
            """
            1545
            中正區黎明里中山南路8號
            ➜台大兒童醫院
            ⬇️土城
            ▫️使用優惠卷

            ➖➖♡𝐊𝐊•派車
            """.trimIndent()
        )
        val result = results.single()

        assertNull(result.failureReason)
        assertEquals("1545", result.orderTime)
        assertEquals("中正區黎明里中山南路8號", result.pickup)
        assertEquals("土城", result.destination)
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R8))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R9))
    }
}
