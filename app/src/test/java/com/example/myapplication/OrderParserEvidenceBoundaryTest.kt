package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderParserEvidenceBoundaryTest {
    @Test
    fun keepsPoiPickupTextWhenCoordinateIsNotResolved() {
        val raw = "\u96E8\u7D50 : \u91D1\u96DE\u6BCD\u7F8E\u806F\u793E\n" +
            "[D_TAG]\n" +
            "\u5927\u5FE0\u88575\u5DF724\u865F"

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("\u91D1\u96DE\u6BCD\u7F8E\u806F\u793E", result.pickup)
        assertEquals("\u5927\u5FE0\u88575\u5DF724\u865F", result.destination)
        assertTrue(OrderAutomationPolicy.canAutoReply(result, likelyTruncated = false, isTag = false))
    }

    @Test
    fun keepsExplicitPoiPickupInsteadOfCopyingDropoffForMwOrder() {
        val raw = "MW\u5E02\u5340\u55AE\n" +
            "---------\n" +
            "[P_TAG]\u25CF\u4E2D\u592E\u7814\u7A76\u9662\u5927\u9580\u53E3\n" +
            "[D_TAG]\uFF1A\u6DF1\u5751\u5340\u98A8\u683C\u885751\u865F\n" +
            "\u6642\u9593\uFF1A\u73FE\u5728\n" +
            "\u65E5\u671F\uFF1A\u4ECA\u5929\n" +
            "\u5099\u8A3B\uFF1A"

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW").single()

        assertNull(result.failureReason)
        assertEquals("\u4E2D\u592E\u7814\u7A76\u9662\u5927\u9580\u53E3", result.pickup)
        assertEquals("\u6DF1\u5751\u5340\u98A8\u683C\u885751\u865F", result.destination)
        assertFalse(result.pickup == result.destination)
    }

    @Test
    fun keepsExplicitVenuePickupWhenDropoffIsAirportAlias() {
        val raw = "22\uFF1A00\n" +
            "[P_TAG]\uFF1A\u53F0\u5317\u90A2\u5C0A\u6703\n" +
            "[D_TAG]\uFF1A\u6843\u5712\u6A5F\u5834T1\n" +
            "2\u4EBA/\u7121\u884C\u674E \u53EA\u6709\u96A8\u8EAB\u5305\u5305\n" +
            "$900"

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("\u53F0\u5317\u90A2\u5C0A\u6703", result.pickup)
        assertEquals("\u6843\u5712\u6A5F\u5834\u7B2C\u4E00\u822A\u5EC8", result.destination)
        assertFalse(result.pickup == result.destination)
    }

    @Test
    fun airportReservationOrderDoesNotHoldOnlyBecauseDropoffNeedsBackendGeocode() {
        val raw = "\u2708\uFE0F\u2796.\u6A5F\u5834\u9810\u7D04\u55AE\u2796\u2708\uFE0F\n" +
            "\u822A\u73ED\u7DE8\u865F\uFF1ATR873\n" +
            "\u4E58\u8ECA\u65E5\u671F\uFF1A6/3\n" +
            "\u4E58\u8ECA\u6642\u9593\uFF1A\u843D\u5730\u9810\u8A0800:35\n" +
            "[P_TAG]\uFF1A\u6843\u5712\u6A5F\u5834\u7B2C\u4E00\u822A\u5EC8\n" +
            "[D_TAG]\uFF1A\u5167\u6E56\u5340\u74B0\u5C71\u8DEF\u4E8C\u6BB551\u865F\u4E94\u6A13\n" +
            "\u4E58\u5750\u4EBA\u6578\uFF1A2\n" +
            "\u884C\u674E&\u5C3A\u5BF8\uFF1A\u5169\u4EF629\u5BF8\n" +
            "\u5099\u8A3B\uFF1A\n" +
            "$1100"

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("\u6843\u5712\u6A5F\u5834\u7B2C\u4E00\u822A\u5EC8", result.pickup)
        assertEquals("\u5167\u6E56\u5340\u74B0\u5C71\u8DEF\u4E8C\u6BB551\u865F\u4E94\u6A13", result.destination)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.DROPOFF_UNGEOCODED))
        assertTrue(
            "riskFlags=${result.riskFlags}, pickupConfidence=${result.pickupConfidence}, " +
                "dropoffConfidence=${result.dropoffConfidence}, matchedRules=${result.matchedRules}",
            OrderAutomationPolicy.canAutoReply(result, likelyTruncated = false, isTag = false)
        )
    }

    @Test
    fun treatsReservationArrivalTimeToAddressAsPickupWhenNoDropoffExists() {
        val raw = "\u8A69\u8A69 : \u6211\u8981\u9810\u7D04\u53EB\u8ECA\n" +
            "7:00\u5230\u5167\u58E2\u5409\u6797\u8DEF111\u5DF716\u865F"

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("\u5167\u58E2\u5409\u6797\u8DEF111\u5DF716\u865F", result.pickup)
        assertEquals("", result.destination)
        assertEquals("7:00", result.orderTime)
        assertTrue(result.matchedRules.contains("reservation_time_pickup_arrival"))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.PICKUP_MISSING))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.PICKUP_LOW_CONFIDENCE))
    }

    @Test
    fun dropsStandaloneIntegratedDispatchTemplateTail() {
        val raw = "\u25AC\u25AC\u25AC\u25AC\u2660\uFE0FRM\u3025\u9ED1\u840C\uD83E\uDDF8\u25AC\u25AC\u25AC\u25AC\n" +
            "/\uD83C\uDD9A\uFE0F  \u5167\n" +
            "\u21EA %\u3025\u21EA  %\n" +
            "\u4E3B\u7FA4\u514D\u56DE\u91D1\u8AA0\u5FB5\u512A\u8CEA\u53F8\u6A5F\n" +
            "\u263E\u5BA2[P_TAG]\u672A\uD83C\uDD2F\uFE0F\u5B9A\u8ACB\u5C0E\u822A\u6700\u77ED\n" +
            "\u263E\u5BA2[D_TAG]\u8ACB\u4E3B\u52D5\u79C1\u56DE\u91D1\uD83D\uDE4F"

        val result = OrderParser.parseNotificationMessage(raw)

        assertTrue("result=$result", result.isEmpty())
    }

    @Test
    fun keepsPlainTwoAddressLayoutAsSingleOrder() {
        val raw = "BB : \u65B0\u838A\u5340\u6C11\u5B89\u8DEF272\u865F\n" +
            "\u6797\u53E3\u5340\u56DB\u7DAD\u8DEF176\u865F\n" +
            "\u8D70\u58FD\u5C71\u8DEF"

        val results = OrderParser.parseNotificationMessage(raw)

        assertEquals(1, results.size)
        val result = results.single()
        assertNull(result.failureReason)
        assertEquals("\u65B0\u838A\u5340\u6C11\u5B89\u8DEF272\u865F", result.pickup)
        assertEquals("\u6797\u53E3\u5340\u56DB\u7DAD\u8DEF176\u865F", result.destination)
        assertEquals("\u8D70\u58FD\u5C71\u8DEF", result.remarks)
    }

    @Test
    fun trailingDestinationTagUsesPreviousAddressAsPickup() {
        val raw = "uu : \u65B0\u5E97\u5317\u65B0\u8DEF\u4E8C\u6BB5113\n" +
            "\u6A39\u6797\u5340\u4E2D\u6B63\u8DEF45\u5DF712\u5F045\u865F\u2B07\uFE0F"

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("\u65B0\u5E97\u5317\u65B0\u8DEF\u4E8C\u6BB5113", result.pickup)
        assertEquals("\u6A39\u6797\u5340\u4E2D\u6B63\u8DEF45\u5DF712\u5F045\u865F", result.destination)
        assertFalse(result.pickup == result.destination)
    }
}
