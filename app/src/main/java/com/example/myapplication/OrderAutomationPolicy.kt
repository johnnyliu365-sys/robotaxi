package com.example.myapplication

object OrderAutomationPolicy {
    private val blockingRiskFlags = setOf(
        OrderRiskFlag.PICKUP_MISSING,
        OrderRiskFlag.PICKUP_LOW_CONFIDENCE,
        OrderRiskFlag.NOTIFICATION_TRUNCATED,
        OrderRiskFlag.INTEGRATED_SPLIT_RISK
    )

    fun canAutoReply(parsed: ParsedOrder, likelyTruncated: Boolean, isTag: Boolean): Boolean {
        if (isTag) return true
        if (!parsed.isSuccess || likelyTruncated) return false
        return parsed.riskFlags.none { it in blockingRiskFlags }
    }

    fun blockingRisks(parsed: ParsedOrder): List<OrderRiskFlag> {
        return parsed.riskFlags.filter { it in blockingRiskFlags }
    }
}
