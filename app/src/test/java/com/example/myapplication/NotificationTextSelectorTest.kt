package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationTextSelectorTest {
    @Test
    fun completeMessageBeatsLongerTruncatedTickerText() {
        val ticker = "小伊 : G 大安區仁愛路四段425號\n⬇️汐止區福德一路8..."
        val message = "G 大安區仁愛路四段425號\n⬇️汐止區福德一路86巷54號"
        assertTrue(ticker.length > message.length)

        val selected = NotificationTextSelector.select(
            candidates = listOf(
                RankedNotificationTextCandidate("tickerText", ticker),
                RankedNotificationTextCandidate("EXTRA_TEXT", message),
                RankedNotificationTextCandidate("EXTRA_MESSAGES", message)
            ),
            score = { it.length }
        )

        assertEquals("EXTRA_MESSAGES", selected?.source)
        assertEquals(message, selected?.text)
    }

    @Test
    fun usesPreferredStructuredSourceWhenCompleteCandidatesHaveEqualText() {
        val content = "G 三重區三和路四段181巷245號\n⬇️中山林森北50號"

        val selected = NotificationTextSelector.select(
            candidates = listOf(
                RankedNotificationTextCandidate("tickerText", content),
                RankedNotificationTextCandidate("EXTRA_TEXT", content),
                RankedNotificationTextCandidate("EXTRA_MESSAGES", content)
            ),
            score = { it.length }
        )

        assertEquals("EXTRA_MESSAGES", selected?.source)
    }

    @Test
    fun keepsTruncatedEvidenceWhenNoCompleteCandidateExists() {
        val onlyEvidence = "MW市區單\n上車：板橋區國慶路149巷13弄3號..."

        val selected = NotificationTextSelector.select(
            candidates = listOf(RankedNotificationTextCandidate("EXTRA_TEXT", onlyEvidence)),
            score = { it.length }
        )

        assertEquals(onlyEvidence, selected?.text)
        assertTrue(NotificationTextSelector.hasVisibleTruncation(selected?.text.orEmpty()))
    }
}
