package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class ClaimReplyPolicyTest {
    private fun order(
        pickup: String,
        dropoff: String = "",
        orderTime: String = "",
        fullContent: String = "",
        groupName: String = "測試群",
        timestamp: Long = 1L
    ): CapturedOrder {
        return CapturedOrder(
            id = "claim-test-${pickup.hashCode()}-${dropoff.hashCode()}",
            groupName = groupName,
            dispatcher = "派單員",
            fullContent = fullContent.ifBlank { "上車:$pickup\n下車:$dropoff\n時間:$orderTime" },
            roadName = pickup,
            destination = dropoff,
            orderTime = orderTime,
            timestamp = timestamp
        )
    }

    private fun withActiveOrders(vararg activeOrders: CapturedOrder, block: () -> Unit) {
        OrderRepository.orders.clear()
        OrderRepository.orders.addAll(activeOrders)
        try {
            block()
        } finally {
            OrderRepository.orders.clear()
        }
    }

    private fun tpeMillis(year: Int, month: Int, day: Int, hour: Int, minute: Int): Long {
        return Calendar.getInstance(TimeZone.getTimeZone("Asia/Taipei")).apply {
            set(Calendar.YEAR, year)
            set(Calendar.MONTH, month - 1)
            set(Calendar.DAY_OF_MONTH, day)
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis
    }

    @Test
    fun claimBaseUsesPickupRoadOnlyWhenNoSameGroupPickupCollision() {
        val order = order(
            pickup = "忠孝東路四段201號",
            dropoff = "新北市淡水區中正路一段1號"
        )

        assertEquals("忠孝", OrderRepository.buildClaimPayloadBase(order))
    }

    @Test
    fun claimBaseUsesTwoCharRoadStem() {
        val order = order(
            pickup = "台北市中山區中山北路一段83巷9號",
            dropoff = "台北市信義區市府路1號"
        )

        assertEquals("中山", OrderRepository.buildClaimPayloadBase(order))
    }

    @Test
    fun claimBaseAddsDropoffWhenSameGroupPickupKeywordCollides() {
        val order = order(
            pickup = "忠孝東路四段201號",
            dropoff = "新北市淡水區中正路一段1號",
            timestamp = 100_000L
        )
        val other = order(
            pickup = "忠孝東路四段270號",
            dropoff = "台北市中山區民生東路一段77號",
            timestamp = 101_000L
        )

        withActiveOrders(order, other) {
            assertEquals("忠孝淡水", OrderRepository.buildClaimPayloadBase(order))
        }
    }

    @Test
    fun claimBaseIgnoresPickupCollisionOutsideSameGroup() {
        val order = order(
            pickup = "中山北路一段83巷9號",
            dropoff = "信義區市府路1號",
            groupName = "測試群A",
            timestamp = 100_000L
        )
        val other = order(
            pickup = "中山路100號",
            dropoff = "淡水區",
            groupName = "測試群B",
            timestamp = 101_000L
        )

        withActiveOrders(order, other) {
            assertEquals("中山", OrderRepository.buildClaimPayloadBase(order))
        }
    }

    @Test
    fun claimBaseFallsBackToPickupOnlyWhenDropoffMissing() {
        val order = order(pickup = "沙崙路333")

        assertEquals("沙崙", OrderRepository.buildClaimPayloadBase(order))
    }

    @Test
    fun claimBaseUsesContiguousLandmarkKeyword() {
        val order = order(pickup = "四季之旅", dropoff = "卓訓德診所")

        assertEquals("四季", OrderRepository.buildClaimPayloadBase(order))
    }

    @Test
    fun claimBaseUsesLatinAndStationLandmarkKeyword() {
        val order = order(pickup = "ATT UNIQLO", dropoff = "台北車站")

        assertEquals("ATT", OrderRepository.buildClaimPayloadBase(order))
    }

    @Test
    fun immediateReadySelectionUsesEtaResult() {
        val order = order(pickup = "忠孝東路四段201號", dropoff = "淡水區")

        assertEquals("10", OrderRepository.decideClaimEtaText(order, OrderRepository.READY_REPLY_TEXT, 10))
    }

    @Test
    fun reservationOrderMapsEtaToReadyAndLateBuckets() {
        val now = tpeMillis(2026, 6, 30, 12, 0)
        val order = order(
            pickup = "忠孝東路四段201號",
            dropoff = "淡水區",
            orderTime = "12:20"
        )

        assertEquals(OrderRepository.READY_REPLY_TEXT, OrderRepository.decideClaimEtaText(order, "10", 15, now))
        assertEquals(OrderRepository.LATE_5_REPLY_TEXT, OrderRepository.decideClaimEtaText(order, "10", 25, now))
        assertEquals(OrderRepository.LATE_10_REPLY_TEXT, OrderRepository.decideClaimEtaText(order, "10", 30, now))
        assertEquals("32", OrderRepository.decideClaimEtaText(order, "10", 32, now))
    }

    @Test
    fun reservationTimeParsesCompactFourDigitTime() {
        val now = tpeMillis(2026, 6, 30, 21, 0)
        val order = order(
            pickup = "忠孝東路四段201號",
            dropoff = "淡水區",
            orderTime = "2130"
        )

        assertEquals(tpeMillis(2026, 6, 30, 21, 30), OrderRepository.extractReservationAtMillis(order, now))
    }
}
