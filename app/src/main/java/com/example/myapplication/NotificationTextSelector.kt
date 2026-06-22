package com.example.myapplication

internal data class RankedNotificationTextCandidate(
    val source: String,
    val text: String
)

internal object NotificationTextSelector {
    fun select(
        candidates: List<RankedNotificationTextCandidate>,
        score: (String) -> Int
    ): RankedNotificationTextCandidate? {
        val usableCandidates = candidates.filter { it.text.isNotBlank() }
        val completeCandidates = usableCandidates.filterNot { hasVisibleTruncation(it.text) }
        val pool = completeCandidates.ifEmpty { usableCandidates }

        return pool.maxWithOrNull(
            compareBy<RankedNotificationTextCandidate> { score(it.text) }
                .thenBy { sourcePriority(it.source) }
                .thenBy { it.text.length }
        )
    }

    internal fun hasVisibleTruncation(text: String): Boolean {
        return text.contains("...") || text.contains('\u2026')
    }

    private fun sourcePriority(source: String): Int {
        return when (source) {
            "EXTRA_MESSAGES" -> 50
            "EXTRA_BIG_TEXT" -> 40
            "EXTRA_TEXT" -> 30
            "EXTRA_TEXT_LINES" -> 20
            "EXTRA_HISTORIC_MESSAGES" -> 10
            "tickerText" -> 0
            else -> 0
        }
    }
}
