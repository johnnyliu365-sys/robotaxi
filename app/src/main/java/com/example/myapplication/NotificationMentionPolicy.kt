package com.example.myapplication

internal object NotificationMentionPolicy {
    fun isUserTagMention(rawText: String, userTag: String): Boolean {
        return extractUserTagMessage(rawText, userTag) != null
    }

    fun extractUserTagMessage(rawText: String, userTag: String): String? {
        val tag = normalizeUserTag(userTag)
        if (tag.isBlank()) return null

        val text = rawText.replace('\uFF20', '@')
        var searchStart = 0
        while (searchStart < text.length) {
            val atIndex = text.indexOf('@', searchStart)
            if (atIndex < 0) return null

            val afterAt = text.substring(atIndex + 1).trimStart()
            if (startsWithMentionTarget(afterAt, tag)) {
                return afterAt
                    .drop(tag.length)
                    .trimStart(' ', '\t', ':', '\uFF1A', ',', '\uFF0C', '\u3001', '-', '\u2014')
                    .trim()
            }
            searchStart = atIndex + 1
        }
        return null
    }

    private fun normalizeUserTag(userTag: String): String {
        return userTag.trim()
            .trimStart('@', '\uFF20')
            .trim()
    }

    private fun startsWithMentionTarget(text: String, tag: String): Boolean {
        val prefix = text.take(tag.length)
        if (!prefix.equals(tag, ignoreCase = true)) return false
        if (text.length == tag.length) return true
        val next = text[tag.length]
        return next.isWhitespace() ||
            next in setOf(':', '\uFF1A', ',', '\uFF0C', '\u3001', '-', '\u2014') ||
            Character.getType(next) == Character.OTHER_SYMBOL.toInt()
    }
}
