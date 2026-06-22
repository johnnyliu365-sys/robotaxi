package com.example.myapplication

import java.util.Locale

object CompetitionReplyAuditPolicy {
    const val MATCH_WINDOW_MS = 10_000L
    const val CLAIM_EVIDENCE_WINDOW_MS = 180_000L

    data class RecentOrderEvent(
        val orderId: String,
        val groupName: String,
        val pickup: String,
        val dropoff: String,
        val receivedAt: Long,
        val ingestSequence: Long,
        val rawText: String
    )

    data class ClaimReplyAssessment(
        val isClaimLike: Boolean,
        val kind: String,
        val normalizedText: String,
        val bidKeyword: String? = null,
        val bidEtaMinutes: Int? = null,
        val bidReportEtaMinutes: Int? = null
    )

    fun assessClaimReply(rawText: String): ClaimReplyAssessment {
        val text = normalizeReplyText(rawText)
        val compactText = text.replace("\\s+".toRegex(), "")
        if (compactText.isBlank()) return ClaimReplyAssessment(false, "BLANK", compactText)
        if (hasCancelChangeOrReminderCue(text)) {
            return ClaimReplyAssessment(false, "CANCEL_CHANGE_REMINDER", compactText)
        }
        if (hasOrderOrCarCardCue(text)) {
            return ClaimReplyAssessment(false, "ORDER_OR_CARD_TEXT", compactText)
        }

        val withoutMention = stripLeadingMentions(text).replace("\\s+".toRegex(), "")
        if (EXACT_ETA_RE.matches(withoutMention)) {
            return ClaimReplyAssessment(true, "EXACT_ETA", compactText, bidEtaMinutes = etaTokenToMinutes(withoutMention))
        }

        parseStructuredBid(withoutMention)?.let { return it.copy(normalizedText = compactText) }

        val hasMention = compactText.contains("@")
        val hasRouteText = ROUTE_TEXT_RE.containsMatchIn(compactText)
        val hasEtaToken = ETA_TOKEN_RE.containsMatchIn(compactText)
        if (hasMention && (hasRouteText || hasEtaToken)) {
            return ClaimReplyAssessment(true, "MENTION_ROUTE_OR_ETA", compactText)
        }

        return ClaimReplyAssessment(false, "NOT_CLAIM_REPLY", compactText)
    }

    fun isSuspectedClaimReply(rawText: String): Boolean {
        return assessClaimReply(rawText).isClaimLike
    }

    fun findRecentOrderMatch(
        groupName: String,
        replyReceivedAt: Long,
        recentOrders: List<RecentOrderEvent>
    ): RecentOrderEvent? {
        return findRecentOrderCandidates(
            groupName = groupName,
            replyReceivedAt = replyReceivedAt,
            recentOrders = recentOrders,
            windowMs = MATCH_WINDOW_MS
        ).maxByOrNull { it.receivedAt }
    }

    fun findRecentOrderCandidates(
        groupName: String,
        replyReceivedAt: Long,
        recentOrders: List<RecentOrderEvent>,
        windowMs: Long
    ): List<RecentOrderEvent> {
        return recentOrders
            .filter { order ->
                order.groupName == groupName &&
                    replyReceivedAt - order.receivedAt in 0..windowMs
            }
            .sortedByDescending { it.receivedAt }
    }

    fun filterCandidatesByBidKeyword(
        candidates: List<RecentOrderEvent>,
        bidKeyword: String?
    ): List<RecentOrderEvent> {
        val keyword = normalizeForMatch(bidKeyword.orEmpty())
        if (keyword.isBlank()) return emptyList()
        return candidates.filter { order ->
            val haystack = normalizeForMatch(
                listOf(order.rawText, order.pickup, order.dropoff).joinToString(" ")
            )
            haystack.contains(keyword)
        }
    }

    fun formatDeltaSeconds(deltaMs: Long): String {
        return String.format(Locale.US, "%.1f", deltaMs / 1000.0)
    }

    private fun parseStructuredBid(text: String): ClaimReplyAssessment? {
        if (text.contains("/")) return null

        HURRY_RE.matchEntire(text)?.let { match ->
            val keyword = match.groupValues[1]
            if (!isUsableBidKeyword(keyword)) return null
            return ClaimReplyAssessment(
                isClaimLike = true,
                kind = "ROUTE_ETA_WITH_REPORT_ETA",
                normalizedText = text,
                bidKeyword = keyword,
                bidEtaMinutes = match.groupValues[2].toIntOrNull(),
                bidReportEtaMinutes = match.groupValues[3].toIntOrNull()
            )
        }

        READY_RE.matchEntire(text)?.let { match ->
            val keyword = match.groupValues[1]
            if (!isUsableBidKeyword(keyword)) return null
            return ClaimReplyAssessment(
                isClaimLike = true,
                kind = "ROUTE_READY",
                normalizedText = text,
                bidKeyword = keyword,
                bidEtaMinutes = null
            )
        }

        MINUTE_BID_RE.matchEntire(text)?.let { match ->
            val keyword = match.groupValues[1]
            if (!isUsableBidKeyword(keyword)) return null
            return ClaimReplyAssessment(
                isClaimLike = true,
                kind = "ROUTE_ETA",
                normalizedText = text,
                bidKeyword = keyword,
                bidEtaMinutes = match.groupValues[2].toIntOrNull()
            )
        }

        return null
    }

    private fun normalizeReplyText(rawText: String): String {
        var text = rawText.trim()
        val speakerMatch = SPEAKER_PREFIX_RE.find(text)
        if (speakerMatch != null) {
            text = speakerMatch.groupValues[1].trim()
        }
        return text
            .map { ch ->
                when (ch) {
                    in '\uFF10'..'\uFF19' -> ('0'.code + (ch.code - '\uFF10'.code)).toChar()
                    else -> ch
                }
            }
            .joinToString("")
            .replace("\\s+".toRegex(), " ")
            .trim()
    }

    private fun stripLeadingMentions(rawText: String): String {
        return rawText
            .replace(LEADING_MENTION_WITH_SPACE_RE, "")
            .replace(LEADING_LATIN_MENTION_BEFORE_CJK_RE, "")
    }

    private fun etaTokenToMinutes(token: String): Int? {
        return token.removeSuffix("\u5206").toIntOrNull()
    }

    private fun isUsableBidKeyword(keyword: String): Boolean {
        if (keyword.isBlank()) return false
        if (!KEYWORD_RE.matches(keyword)) return false
        if (looksLikeFullAddress(keyword)) return false
        return true
    }

    private fun looksLikeFullAddress(text: String): Boolean {
        return ADDRESS_WITH_NUMBER_RE.containsMatchIn(text)
    }

    private fun normalizeForMatch(value: String): String {
        return value
            .lowercase(Locale.ROOT)
            .replace("[^\\p{L}\\p{N}\\u4e00-\\u9fff]".toRegex(), "")
    }

    private fun hasOrderOrCarCardCue(text: String): Boolean {
        val cues = listOf(
            "\u0050\u005f\u0054\u0041\u0047", // P_TAG
            "\u0044\u005f\u0054\u0041\u0047", // D_TAG
            "\u4e0a\u8eca",
            "\u4e0b\u8eca",
            "\u76ee\u5730",
            "\u76ee\u7684",
            "\u6642\u9593",
            "\u65e5\u671f",
            "\u5099\u8a3b",
            "\u4e2d\u9014",
            "\u53eb\u8eca",
            "\u4e58\u8eca",
            "\u822a\u73ed",
            "\u7de8\u865f",
            "\u8eca\u6b3e",
            "\u8eca\u578b",
            "\u8eca\u724c",
            "\u8eca\u8272",
            "\u99d5\u99db",
            "\u540d\u7a31",
            "\u540d\u5b57"
        )
        return cues.any { text.contains(it, ignoreCase = true) }
    }

    private fun hasCancelChangeOrReminderCue(text: String): Boolean {
        val cues = listOf(
            "\u53d6\u6d88",
            "\u4e0d\u7528",
            "\u66f4\u6539",
            "\u6539\u6642\u9593",
            "\u6539\u9ede",
            "\u6539\u5730\u9ede",
            "\u63d0\u9192",
            "\u770b\u7fa4",
            "\u7a0d\u7b49",
            "\u5ba2\u4eba\u6539",
            "\u5ba2\u66f4\u6539"
        )
        return cues.any { text.contains(it) }
    }

    private val SPEAKER_PREFIX_RE = Regex("^.{1,32}\\s*[:\\uFF1A]\\s*(.+)$")
    private val LEADING_MENTION_WITH_SPACE_RE = Regex("^(@\\S{1,32}\\s+)+")
    private val LEADING_LATIN_MENTION_BEFORE_CJK_RE = Regex("^@[A-Za-z0-9_.\\-]{1,32}(?=[\\u4e00-\\u9fff])")
    private val EXACT_ETA_RE = Regex("^(?:\\u6e96|5|10|15|20)(?:\\u5206)?$")
    private val ETA_TOKEN_RE = Regex("(?<!\\d)(?:\\u6e96|5|10|15|20)(?!\\d)")
    private val ROUTE_TEXT_RE = Regex("(\\u8def|\\u8857|\\u5927\\u9053|\\u6bb5|\\u5df7|\\u5f04|\\u865f|\\u53f7)")
    private val KEYWORD_RE = Regex("[\\p{L}\\u4e00-\\u9fff]{1,24}")
    private val HURRY_RE = Regex("^([\\p{L}\\u4e00-\\u9fff]{1,24})(\\d{1,2})\\u50ac(\\d{1,2})$")
    private val READY_RE = Regex("^([\\p{L}\\u4e00-\\u9fff]{1,24})\\u6e96$")
    private val MINUTE_BID_RE = Regex("^([\\p{L}\\u4e00-\\u9fff]{1,24})(\\d{1,2})(?:\\u5206)?$")
    private val ADDRESS_WITH_NUMBER_RE = Regex("(\\u8def|\\u8857|\\u5927\\u9053|\\u6bb5|\\u5df7|\\u5f04|\\u865f|\\u53f7).*[0-9]")
}
