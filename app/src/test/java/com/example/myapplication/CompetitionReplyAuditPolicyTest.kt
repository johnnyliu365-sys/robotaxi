package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CompetitionReplyAuditPolicyTest {
    @Test
    fun detectsFastClaimReplyTokens() {
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u6e96"))
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u53f8\u6a5fA : 10"))
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("@\u5c0f\u4f0a \u5317\u65b0\u8def69\u5df740\u865f 5"))
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u6797\u68ee10"))
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u9577\u5b8910"))
        assertTrue(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u6797\u68ee\u6e96"))
        assertFalse(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u8b1d\u8b1d"))
        assertFalse(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u8eca\u578b\uff1a\u767d\u8272"))
        assertFalse(CompetitionReplyAuditPolicy.isSuspectedClaimReply("\u4e0a\u8eca\uff1a\u6797\u68ee\u5317\u8def413\u865f"))
    }

    @Test
    fun extractsBidKeywordAndEta() {
        val routeEta = CompetitionReplyAuditPolicy.assessClaimReply("\u6797\u68ee10")
        assertTrue(routeEta.isClaimLike)
        assertEquals("ROUTE_ETA", routeEta.kind)
        assertEquals("\u6797\u68ee", routeEta.bidKeyword)
        assertEquals(10, routeEta.bidEtaMinutes)

        val changAnEta = CompetitionReplyAuditPolicy.assessClaimReply("\u9577\u5b8910")
        assertTrue(changAnEta.isClaimLike)
        assertEquals("ROUTE_ETA", changAnEta.kind)
        assertEquals("\u9577\u5b89", changAnEta.bidKeyword)
        assertEquals(10, changAnEta.bidEtaMinutes)

        val routeReady = CompetitionReplyAuditPolicy.assessClaimReply("\u5317\u65b0\u6e96")
        assertTrue(routeReady.isClaimLike)
        assertEquals("ROUTE_READY", routeReady.kind)
        assertEquals("\u5317\u65b0", routeReady.bidKeyword)
        assertNull(routeReady.bidEtaMinutes)

        val mentionRouteEta = CompetitionReplyAuditPolicy.assessClaimReply("@Angel\u6c5f\u535710\u5206")
        assertTrue(mentionRouteEta.isClaimLike)
        assertEquals("ROUTE_ETA", mentionRouteEta.kind)
        assertEquals("\u6c5f\u5357", mentionRouteEta.bidKeyword)
        assertEquals(10, mentionRouteEta.bidEtaMinutes)

        val cjkMentionWithSpace = CompetitionReplyAuditPolicy.assessClaimReply("@\u5c0f\u96ef\u96ef \u8ca1\u5e9c15")
        assertTrue(cjkMentionWithSpace.isClaimLike)
        assertEquals("ROUTE_ETA", cjkMentionWithSpace.kind)
        assertEquals("\u8ca1\u5e9c", cjkMentionWithSpace.bidKeyword)
        assertEquals(15, cjkMentionWithSpace.bidEtaMinutes)
    }

    @Test
    fun keywordCanNarrowRecentOrderCandidates() {
        val linSen = CompetitionReplyAuditPolicy.RecentOrderEvent(
            orderId = "order-linsen",
            groupName = "MW",
            pickup = "\u6797\u68ee\u5317\u8def413\u865f",
            dropoff = "\u6843\u5712",
            receivedAt = 1_000L,
            ingestSequence = 7L,
            rawText = "\u4e0a\u8eca\uff1a\u6797\u68ee\u5317\u8def413\u865f\n\u4e0b\u8eca\uff1a\u6843\u5712"
        )
        val sanChong = CompetitionReplyAuditPolicy.RecentOrderEvent(
            orderId = "order-sanchong",
            groupName = "MW",
            pickup = "\u4e09\u91cd\u91cd\u65b0\u8def50\u865f",
            dropoff = "",
            receivedAt = 2_000L,
            ingestSequence = 8L,
            rawText = "\u4e09\u91cd\u91cd\u65b0\u8def50\u865f"
        )

        val narrowed = CompetitionReplyAuditPolicy.filterCandidatesByBidKeyword(
            listOf(linSen, sanChong),
            "\u6797\u68ee"
        )

        assertEquals(listOf("order-linsen"), narrowed.map { it.orderId })
    }

    @Test
    fun keywordCanMatchPoiInsideRawOrderText() {
        val jiangNan = CompetitionReplyAuditPolicy.RecentOrderEvent(
            orderId = "order-jiangnan",
            groupName = "TR",
            pickup = "\u6de1\u6c34\u6c99\u5d19\u8def\u4e00\u6bb5133\u865f",
            dropoff = "\u4e09\u91cd\u9577\u69ae\u8def8\u865f",
            receivedAt = 1_000L,
            ingestSequence = 7L,
            rawText = "\u4e0a\u8eca\n\u6de1\u6c34\u6c99\u5d19\u8def\u4e00\u6bb5133\u865f\n\u6c5f\u5357\u5927\u5b85\n\n\u4e0b\u8eca\n\u4e09\u91cd\u9577\u69ae\u8def8\u865f"
        )
        val other = CompetitionReplyAuditPolicy.RecentOrderEvent(
            orderId = "order-other",
            groupName = "TR",
            pickup = "\u4e94\u80a1\u767b\u6797\u8def77\u5df712\u865f",
            dropoff = "",
            receivedAt = 1_100L,
            ingestSequence = 8L,
            rawText = "\u4e0a\u8eca\uff1a\u4e94\u80a1\u767b\u6797\u8def77\u5df712\u865f"
        )

        val narrowed = CompetitionReplyAuditPolicy.filterCandidatesByBidKeyword(
            listOf(jiangNan, other),
            "\u6c5f\u5357"
        )

        assertEquals(listOf("order-jiangnan"), narrowed.map { it.orderId })
    }

    @Test
    fun onlyMatchesRepliesWithinTenSecondsAfterOrder() {
        val order = CompetitionReplyAuditPolicy.RecentOrderEvent(
            orderId = "order-1",
            groupName = "MW",
            pickup = "\u5317\u65b0\u8def69\u5df740\u865f",
            dropoff = "\u6843\u5712",
            receivedAt = 1_000L,
            ingestSequence = 7L,
            rawText = "\u4e0a\u8eca\uff1a\u5317\u65b0\u8def69\u5df740\u865f\n\u4e0b\u8eca\uff1a\u6843\u5712"
        )

        assertEquals(
            "order-1",
            CompetitionReplyAuditPolicy.findRecentOrderMatch("MW", 10_900L, listOf(order))?.orderId
        )
        assertNull(CompetitionReplyAuditPolicy.findRecentOrderMatch("MW", 11_100L, listOf(order)))
        assertNull(CompetitionReplyAuditPolicy.findRecentOrderMatch("MK", 2_000L, listOf(order)))
    }

    @Test
    fun formatsDeltaAtTenthSecondPrecision() {
        assertEquals("0.9", CompetitionReplyAuditPolicy.formatDeltaSeconds(940L))
        assertEquals("1.0", CompetitionReplyAuditPolicy.formatDeltaSeconds(960L))
    }
}
