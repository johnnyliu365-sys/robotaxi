package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class OrderReportConsolidationPolicyTest {
    private fun order(
        id: String,
        pickup: String,
        destination: String,
        timestamp: Long,
        group: String = "MK&KK",
        truncated: Boolean = false
    ) = CapturedOrder(
        id = id,
        groupName = group,
        dispatcher = "dispatcher",
        fullContent = pickup,
        roadName = pickup,
        destination = destination,
        timestamp = timestamp,
        isLikelyTruncated = truncated
    )

    @Test
    fun mergesCondensedPickupOnlyOrderIntoPriorCompleteOrder() {
        val complete = order("complete", "南港研究院路二段130號", "汐止區大同路一段344號", 1_000L)
        val condensed = order("condensed", "南港研究院路二段130號", "", 11_000L)

        val result = OrderReportConsolidationPolicy.findCompleteMatch(condensed, listOf(complete))

        assertEquals("complete", result?.id)
    }

    @Test
    fun doesNotMergeSamePickupWhenCompleteDestinationsConflict() {
        val first = order("first", "中山北路一段1號", "板橋", 1_000L)
        val second = order("second", "中山北路一段1號", "淡水", 2_000L)
        val condensed = order("condensed", "中山北路一段1號", "", 11_000L)

        assertNull(OrderReportConsolidationPolicy.findCompleteMatch(condensed, listOf(first, second)))
    }

    @Test
    fun doesNotMergeTruncatedOrDifferentPickupOrder() {
        val complete = order("complete", "南港研究院路二段130號", "汐止", 1_000L)
        val truncated = order("truncated", "南港研究院路二段130號", "", 11_000L, truncated = true)
        val otherPickup = order("other", "南港研究院路二段131號", "", 11_000L)

        assertNull(OrderReportConsolidationPolicy.findCompleteMatch(truncated, listOf(complete)))
        assertNull(OrderReportConsolidationPolicy.findCompleteMatch(otherPickup, listOf(complete)))
    }

    @Test
    fun doesNotMergeWhenCondensedOrderAppearsAfterOneMinute() {
        val complete = order("complete", "南港研究院路二段130號", "汐止", 1_000L)
        val condensed = order("condensed", "南港研究院路二段130號", "", 62_000L)

        assertNull(OrderReportConsolidationPolicy.findCompleteMatch(condensed, listOf(complete)))
    }
}
