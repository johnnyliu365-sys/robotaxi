package com.example.myapplication

internal object NotificationMentionPolicy {
    fun isUserTagMention(rawText: String, userTag: String): Boolean {
        val tag = userTag.trim().trimStart('@', '＠').trim()
        if (tag.isBlank()) return false
        val pattern = Regex(
            "(^|[\\s\\p{Punct}\\p{So}\\p{Sk}])[@＠]\\s*${Regex.escape(tag)}(?=$|[\\s\\p{Punct}\\p{So}\\p{Sk}])"
        )
        return pattern.containsMatchIn(rawText)
    }
}
