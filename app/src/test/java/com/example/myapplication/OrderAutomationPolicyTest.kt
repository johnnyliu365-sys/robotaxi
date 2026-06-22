package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderAutomationPolicyTest {
    @Test
    fun blocksIntegratedSplitRiskEvenWhenPickupAndDropoffWereExtracted() {
        val parsed = ParsedOrder(
            sourceText = "松山機場\n下車：淡水\n中山北路",
            cleanedText = "松山機場\n下車：淡水\n中山北路",
            pickup = "松山機場",
            destination = "淡水",
            riskFlags = listOf(OrderRiskFlag.INTEGRATED_SPLIT_RISK)
        )

        assertFalse(OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated = false, isTag = false))
    }

    @Test
    fun allowsExplicitDestinationWhenOnlyGeocodeStillNeedsBackendResolution() {
        val parsed = ParsedOrder(
            sourceText = "板橋文化路二段385之7號\n下車：中山區",
            cleanedText = "板橋文化路二段385之7號\n下車：中山區",
            pickup = "板橋文化路二段385之7號",
            destination = "中山區",
            riskFlags = listOf(OrderRiskFlag.DROPOFF_UNGEOCODED)
        )

        assertTrue(OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated = false, isTag = false))
    }

    @Test
    fun doesNotBlockOnlyBecauseManualReviewIsDerivedWithoutConcreteBlockingRisk() {
        val parsed = ParsedOrder(
            sourceText = "上車：板橋\n下車：台北",
            cleanedText = "上車：板橋\n下車：台北",
            pickup = "板橋",
            destination = "台北",
            riskFlags = listOf(OrderRiskFlag.MANUAL_REVIEW_REQUIRED)
        )

        assertTrue(OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated = false, isTag = false))
    }

    @Test
    fun blocksConcretePickupLowConfidenceRisk() {
        val parsed = ParsedOrder(
            sourceText = "上車：板橋\n下車：台北",
            cleanedText = "上車：板橋\n下車：台北",
            pickup = "板橋",
            destination = "台北",
            riskFlags = listOf(OrderRiskFlag.PICKUP_LOW_CONFIDENCE, OrderRiskFlag.MANUAL_REVIEW_REQUIRED)
        )

        assertFalse(OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated = false, isTag = false))
    }

    @Test
    fun allowsPickupOnlyOrderWhenOnlyDropoffIsMissing() {
        val parsed = ParsedOrder(
            sourceText = "1545\n三芝馬偕護專舊棟",
            cleanedText = "1545\n三芝馬偕護專舊棟",
            pickup = "三芝馬偕護專舊棟",
            destination = "",
            riskFlags = listOf(OrderRiskFlag.DROPOFF_MISSING)
        )

        assertTrue(OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated = false, isTag = false))
        assertFalse(OrderAutomationPolicy.blockingRisks(parsed).contains(OrderRiskFlag.DROPOFF_MISSING))
    }
    @Test
    fun doesNotHoldParsedOrderOnlyBecausePickupCoordinateIsMissing() {
        val order = CapturedOrder(
            id = "missing-pickup-coordinate",
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "上車：未知社區\n下車：板橋",
            roadName = "未知社區",
            destination = "板橋",
            timestamp = 1L,
            canAutoReply = true
        )

        assertFalse(OrderRepository.shouldHoldForPickupEtaReview(order, isParsed = true))
        assertTrue(OrderRepository.buildEtaDestination(order).isNotBlank())
    }

    @Test
    fun allowsLandmarkPickupTextToReachEtaWithoutFrontendCoordinateHold() {
        val order = CapturedOrder(
            id = "landmark-pickup-without-local-coordinate",
            groupName = "MW主群派單",
            dispatcher = "建豐",
            fullContent = "上車●京站時尚廣場\n目地：長安街331巷48號",
            roadName = "京站時尚廣場",
            destination = "長安街331巷48號",
            timestamp = 1L,
            canAutoReply = true
        )

        assertFalse(OrderRepository.shouldHoldForPickupEtaReview(order, isParsed = true))
        assertTrue(OrderRepository.buildEtaDestination(order).contains("京站"))
    }

    @Test
    fun allowsAutoReplyDecisionWhenPickupCoordinateIsResolved() {
        val order = CapturedOrder(
            id = "resolved-pickup-coordinate",
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "上車：北新路69巷40號\n下車：板橋",
            roadName = "北新路69巷40號",
            destination = "板橋",
            timestamp = 1L,
            lat = 24.98,
            lng = 121.54,
            canAutoReply = true
        )

        assertFalse(OrderRepository.shouldHoldForPickupEtaReview(order, isParsed = true))
        assertTrue(OrderRepository.hasReliablePickupTarget(order))
    }

    @Test
    fun allowsExplicitRoadAddressToUseTextEtaWhenLocalCoordinateIsMissing() {
        val order = CapturedOrder(
            id = "explicit-road-address-without-local-coordinate",
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "上車：淡水區北新路192號\n下車：蘆洲區中正路263巷2號",
            roadName = "淡水區北新路192號",
            destination = "蘆洲區中正路263巷2號",
            timestamp = 1L,
            canAutoReply = true
        )

        assertFalse(OrderRepository.shouldHoldForPickupEtaReview(order, isParsed = true))
        assertTrue(OrderRepository.hasReliablePickupTarget(order))
        assertTrue(OrderRepository.hasReliablePickupTextTarget(order.roadName))
    }

    @Test
    fun allowsStreetPlusStorePoiToUseTextEtaWhenCoordinateIsMissing() {
        val order = CapturedOrder(
            id = "street-store-poi-without-local-coordinate",
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "錦州街麥當勞\n⬇️三重",
            roadName = "錦州街麥當勞",
            destination = "三重",
            timestamp = 1L,
            canAutoReply = true
        )

        assertFalse(OrderRepository.shouldHoldForPickupEtaReview(order, isParsed = true))
        assertTrue(OrderRepository.hasReliablePickupTarget(order))
        assertTrue(OrderRepository.hasReliablePickupTextTarget(order.roadName))
    }
}
