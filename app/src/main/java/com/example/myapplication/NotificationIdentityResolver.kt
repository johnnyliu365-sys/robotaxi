package com.example.myapplication

internal data class NotificationIdentity(
    val groupName: String,
    val dispatcher: String
)

internal object NotificationIdentityResolver {
    fun resolve(
        title: String,
        conversationTitle: String,
        subText: String,
        tickerText: String = "",
        monitoredGroups: List<String>
    ): NotificationIdentity {
        val groupCandidates = listOf(
            conversationTitle,
            subText,
            title.substringBefore('\uFF1A').substringBefore(':')
        )
            .plus(extractTickerGroupCandidates(tickerText))
            .map { it.trim() }
            .filter { it.isNotBlank() }
            .distinct()

        val matchedGroup = groupCandidates.firstOrNull { candidate ->
            monitoredGroups.any { configuredGroup ->
                matchesConfiguredGroup(candidate, configuredGroup)
            }
        }

        val fallbackGroup = conversationTitle.trim()
            .ifBlank { subText.trim() }
            .ifBlank { title.substringBefore('\uFF1A').substringBefore(':').trim() }
            .ifBlank { "未知群組" }
        val groupName = matchedGroup ?: fallbackGroup
        val dispatcher = resolveDispatcher(title, groupName, tickerText)

        return NotificationIdentity(
            groupName = groupName,
            dispatcher = dispatcher
        )
    }

    fun matchesConfiguredGroup(candidate: String, configuredGroup: String): Boolean {
        val cleanCandidate = candidate.trim()
        val cleanConfigured = configuredGroup.trim()
        if (cleanCandidate.isBlank() || cleanConfigured.isBlank()) return false
        if (cleanCandidate.contains(cleanConfigured, ignoreCase = true)) return true
        if (cleanConfigured.contains(cleanCandidate, ignoreCase = true)) return true

        val normalizedCandidate = normalizeGroupForMatch(cleanCandidate)
        val normalizedConfigured = normalizeGroupForMatch(cleanConfigured)
        if (normalizedCandidate.length < 4 || normalizedConfigured.length < 4) return false
        return normalizedCandidate.contains(normalizedConfigured, ignoreCase = true) ||
            normalizedConfigured.contains(normalizedCandidate, ignoreCase = true)
    }

    fun isConfiguredMwNoMentionGroup(candidate: String, monitoredGroups: List<String>): Boolean {
        return monitoredGroups.any { configuredGroup ->
            matchesConfiguredGroup(candidate, configuredGroup) &&
                isMwNoMentionConfiguredGroup(configuredGroup)
        }
    }

    private fun resolveDispatcher(title: String, groupName: String, tickerText: String): String {
        val cleanTitle = title.trim()
        val dispatcherFromTitle = when {
            cleanTitle.contains('\uFF1A') -> cleanTitle.substringAfterLast('\uFF1A').trim()
            cleanTitle.contains(':') -> cleanTitle.substringAfterLast(':').trim()
            matchesConfiguredGroup(cleanTitle, groupName) -> ""
            else -> cleanTitle
        }
        if (dispatcherFromTitle.isNotBlank()) return dispatcherFromTitle

        val ticker = tickerText.trim()
        if (ticker.contains(" : ")) return ticker.substringBefore(" : ").trim()
        if (ticker.contains("：")) return ticker.substringBefore("：").trim()
        return ""
    }

    private fun extractTickerGroupCandidates(tickerText: String): List<String> {
        val ticker = tickerText.trim()
        if (ticker.isBlank()) return emptyList()
        return listOfNotNull(
            ticker.substringBeforeDelimiterOrNull('\uFF1A'),
            ticker.substringBeforeDelimiterOrNull(':'),
            ticker.substringBeforeDelimiterOrNull(" : ")
        )
    }

    private fun String.substringBeforeDelimiterOrNull(delimiter: Char): String? {
        return if (contains(delimiter)) substringBefore(delimiter) else null
    }

    private fun String.substringBeforeDelimiterOrNull(delimiter: String): String? {
        return if (contains(delimiter)) substringBefore(delimiter) else null
    }

    private fun normalizeGroupForMatch(value: String): String {
        return value
            .replace("🈲", "禁")
            .replace("🈚", "無")
            .replace("\uFE0F", "")
            .replace(Regex("[^\\p{L}\\p{N}]"), "")
    }

    private fun isMwNoMentionConfiguredGroup(value: String): Boolean {
        val normalized = normalizeGroupForMatch(value)
        if (!normalized.contains("MW", ignoreCase = true)) return false
        return normalized.contains("派單") || normalized.contains("主群")
    }
}
