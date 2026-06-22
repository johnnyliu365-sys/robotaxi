package com.example.myapplication

object NotificationNoisePolicy {
    fun isPreAdmissionNoise(
        rawText: String,
        groupName: String,
        dispatcher: String,
        monitoredGroups: List<String>
    ): Boolean {
        val text = rawText.trim()
        if (text.isBlank()) return true
        if (isLineMediaOrSystemNotice(text)) return true
        if (isIdentityOnlySummary(text, groupName, dispatcher, monitoredGroups)) return true
        if (isCopiedMwOrderDriverReport(text)) return true
        if (isCarCardLikeNoise(text)) return true
        return false
    }

    fun isMwCopiedOrderSuspectedTruncatedDriverReport(rawText: String): Boolean {
        val compact = rawText.trim().replace("\\s+".toRegex(), "")
        if (!compact.contains("MW市區單")) return false

        val hasCopiedMwPickupShape =
            (compact.contains("Line名字") || compact.contains("Line名稱")) &&
                compact.contains("時間") &&
                (compact.contains("上車") || compact.contains("[P_TAG]") || compact.contains("⬆"))
        if (!hasCopiedMwPickupShape) return false

        val hasDestinationCue = compact.contains("目地") ||
            compact.contains("目的") ||
            compact.contains("下車") ||
            compact.contains("[D_TAG]") ||
            compact.contains("⬇")
        if (hasDestinationCue) return false

        val hasBoundaryMention = Regex(
            "(?s)^\\s*[@＠][^\\s\\n]{1,32}(?:\\s|$)|(?:^|\\s)[@＠][^\\s\\n]{1,32}\\s*$"
        ).containsMatchIn(rawText.trim())
        return !hasBoundaryMention
    }

    private fun isCopiedMwOrderDriverReport(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        val hasMwHeader = compact.contains("MW市區單")
        if (!hasMwHeader) return false

        val hasCopiedMwOrderShape =
            (compact.contains("Line名字") || compact.contains("Line名稱")) &&
                compact.contains("時間") &&
                (compact.contains("上車") || compact.contains("[P_TAG]") || compact.contains("⬆"))
        if (!hasCopiedMwOrderShape) return false

        val trimmed = text.trim()
        val boundaryMention = Regex(
            "(?s)^\\s*[@＠][^\\s\\n]{1,32}(?:\\s|$)|(?:^|\\s)[@＠][^\\s\\n]{1,32}\\s*$"
        )
        return boundaryMention.containsMatchIn(trimmed)
    }

    private fun isCarCardLikeNoise(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        val orderCueRegex = Regex(
            "\\u4E0A\\u8ECA|\\u4E0B\\u8ECA|\\u76EE\\u5730|\\u76EE\\u7684|\\u6642\\u9593|\\u65E5\\u671F|\\u5099\\u8A3B|\\[P_TAG\\]|\\[D_TAG\\]|\\u2B06|\\u2B07"
        )
        if (orderCueRegex.containsMatchIn(compact)) return false

        val driverField = Regex("(?:\\u53F8\\u6A5F|\\u99D5\\u99DB|\\u99D5\\u99DB\\u4EBA)\\s*[\\uFF1A:]")
        val driverCue = Regex("(?:\\u53F8\\u6A5F|\\u99D5\\u99DB|\\u99D5\\u99DB\\u4EBA)")
        val numberField = Regex("\\u7DE8\\u865F\\s*[\\uFF1A:]")
        val nameField = Regex("\\u540D\\u7A31\\s*[\\uFF1A:]")
        val vehicleField = Regex("(?:\\u8ECA\\u578B|\\u8ECA\\u6B3E|\\u8ECA\\u8272|\\u8ECA\\u865F|\\u8ECA\\u724C)\\s*[\\uFF1A:]")
        val sharedRideCue = Regex("\\u5171\\u4E58\\u8CC7\\u8A0A")

        val hasDriver = driverField.containsMatchIn(text)
        val hasDriverCue = driverCue.containsMatchIn(text)
        val hasNumber = numberField.containsMatchIn(text)
        val hasName = nameField.containsMatchIn(text)
        val vehicleFields = vehicleField.findAll(text).count()
        return (hasDriver && hasNumber) ||
            (hasDriver && vehicleFields >= 1) ||
            (hasDriverCue && hasNumber && vehicleFields >= 1) ||
            (hasNumber && hasName && vehicleFields >= 1) ||
            (sharedRideCue.containsMatchIn(text) && (hasDriver || vehicleFields >= 1))
    }

    private fun isLineMediaOrSystemNotice(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        return Regex("(傳送了|傳送)(照片|圖片|影片|貼圖|檔案|語音訊息|位置資訊|聯絡資訊)").containsMatchIn(compact) ||
            compact.contains("收回訊息")
    }

    private fun isIdentityOnlySummary(
        rawText: String,
        groupName: String,
        dispatcher: String,
        monitoredGroups: List<String>
    ): Boolean {
        val text = rawText.trim()
        val compact = normalizeIdentity(text)
        if (compact.isBlank()) return true

        val groupCandidates = monitoredGroups.plus(groupName)
            .map(::normalizeIdentity)
            .filter { it.isNotBlank() }
        val dispatcherCompact = normalizeIdentity(dispatcher)

        val withoutGroup = groupCandidates.fold(compact) { acc, group ->
            acc.replace(group, "")
        }
            .trim(':', '：', '-', ' ')
        val withoutBoth = if (dispatcherCompact.isNotBlank()) {
            withoutGroup.replace(dispatcherCompact, "")
        } else {
            withoutGroup
        }.trim(':', '：', '-', ' ')

        return withoutBoth.isBlank()
    }

    private fun normalizeIdentity(value: String): String {
        return value
            .replace(Regex("[\\s\\p{So}\\p{Sk}\\p{Punct}]+"), "")
            .trim()
    }
}
