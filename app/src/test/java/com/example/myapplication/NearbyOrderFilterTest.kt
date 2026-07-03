package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class NearbyOrderFilterTest {
    private fun order(id: String = "nearby-order", orderTime: String = ""): CapturedOrder {
        return CapturedOrder(
            id = id,
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "pickup\nstable destination",
            roadName = "pickup road 1",
            destination = "stable destination",
            orderTime = orderTime,
            timestamp = 1_782_791_234_000L
        )
    }

    @Before
    fun setUp() {
        OrderRepository::class.java
            .getDeclaredMethod("setClientRole", String::class.java)
            .apply { isAccessible = true }
            .invoke(OrderRepository, "developer")
        OrderRepository.orderDisplayMode = OrderDisplayMode.N
        OrderRepository.nearbyShowsReservationOrders = true
        OrderRepository.nearbyEtaMinutesByOrderId.clear()
    }

    @Test
    fun nearbyModeDropsImmediateOrderWhenEtaLeavesLimit() {
        val order = order()

        OrderRepository.nearbyEtaMinutesByOrderId[order.id] = 10
        assertTrue(OrderRepository.matchesDisplayMode(order))

        OrderRepository.nearbyEtaMinutesByOrderId[order.id] = OrderRepository.currentNearbyMaxMinutes() + 5
        assertFalse(OrderRepository.matchesDisplayMode(order))
    }

    @Test
    fun nearbyModeRequiresReservationEtaAndOnTimeArrival() {
        val order = order(id = "nearby-reservation", orderTime = "23:59")

        assertFalse(OrderRepository.matchesDisplayMode(order))

        OrderRepository.nearbyEtaMinutesByOrderId[order.id] = 0
        assertTrue(OrderRepository.matchesDisplayMode(order))

        OrderRepository.nearbyEtaMinutesByOrderId[order.id] = 2_000
        assertFalse(OrderRepository.matchesDisplayMode(order))
    }

    @Test
    fun nearbyModeHidesReservationOrderWhenReservationToggleIsOff() {
        val order = order(id = "nearby-reservation-toggle-off", orderTime = "23:59")
        OrderRepository.nearbyShowsReservationOrders = false
        OrderRepository.nearbyEtaMinutesByOrderId[order.id] = 0

        assertFalse(OrderRepository.matchesDisplayMode(order))
    }
}
