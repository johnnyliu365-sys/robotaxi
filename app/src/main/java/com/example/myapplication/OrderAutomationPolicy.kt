package com.example.myapplication

object OrderAutomationPolicy {
    private val blockingRiskFlags = setOf(
        OrderRiskFlag.R1,
        OrderRiskFlag.R2,
        OrderRiskFlag.R7,
        OrderRiskFlag.R8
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
