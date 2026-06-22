package com.example.myapplication

object OrderReportConsolidationPolicy {
    const val MATCH_WINDOW_MS = 60_000L

    fun findCompleteMatch(
        condensed: CapturedOrder,
        recentOrders: List<CapturedOrder>
    ): CapturedOrder? {
        if (condensed.isTagMessage ||
            condensed.isLikelyTruncated ||
            condensed.destination.isNotBlank() ||
            condensed.roadName.isBlank()
        ) {
            return null
        }

        val pickup = condensed.roadName.trim()
        val matchingCompleteOrders = recentOrders
            .filter { existing ->
                existing.id != condensed.id &&
                    !existing.isTagMessage &&
                    !existing.isLikelyTruncated &&
                    existing.groupName == condensed.groupName &&
                    existing.roadName.trim() == pickup &&
                    existing.destination.isNotBlank() &&
                    condensed.timestamp - existing.timestamp in 0..MATCH_WINDOW_MS
            }
            .sortedByDescending { it.timestamp }

        val distinctDestinations = matchingCompleteOrders
            .map { it.destination.trim() }
            .filter { it.isNotBlank() }
            .distinct()

        return if (distinctDestinations.size == 1) matchingCompleteOrders.firstOrNull() else null
    }
}
