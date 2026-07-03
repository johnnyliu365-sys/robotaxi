package com.example.myapplication

internal const val C_P0 = "f1"
internal const val C_P1 = "f2"
internal const val C_P2 = "f3"

class OrderParserRules(
    val dynamicNoiseRegex: Regex? = null,
    val dynamicPickupTags: List<String> = emptyList(),
    val dynamicDestTags: List<String> = emptyList()
)

enum class EvidenceConfidence {
    HIGH,
    MEDIUM,
    LOW,
    NONE
}

enum class OrderRiskFlag {
    R1,
    R2,
    R3,
    R4,
    R5,
    R6,
    R7,
    R8,
    R9
}

class DropoffCandidate(
    val text: String,
    val confidence: EvidenceConfidence,
    val sourceRule: String = ""
)

class ParsedOrder(
    val sourceText: String,
    val cleanedText: String,
    val pickup: String,
    val destination: String = "",
    val remarks: String = "",
    val orderTime: String = "",
    val confidence: Double = 0.0,
    val failureReason: String? = null,
    val matchedRules: List<String> = emptyList(),
    val filteredLines: List<String> = emptyList(),
    val pickupLat: Double? = null,
    val pickupLng: Double? = null,
    val pickupNavigationTarget: String = "",
    val pickupConfidence: EvidenceConfidence = EvidenceConfidence.NONE,
    val dropoffConfidence: EvidenceConfidence = EvidenceConfidence.NONE,
    val riskFlags: List<OrderRiskFlag> = emptyList(),
    val dropoffCandidates: List<DropoffCandidate> = emptyList()
) {
    val isSuccess: Boolean
        get() = failureReason == null && pickup.isNotBlank()
}

object OrderParser {
    private const val TAMSUI_JUNJUE_NAVIGATION_TARGET = "淡水北投子1-5號"
    private const val PARSING_PICKUP = "地址解析中..."
    private data class CoordinatePickup(
        val lat: Double,
        val lng: Double,
        val displayLabel: String,
        val lineIndex: Int?
    ) {
        val navigationTarget: String = "$lat,$lng"
    }

    private data class LineBreakProfile(
        val lineCount: Int,
        val blankLineCount: Int,
        val maxBlankRun: Int,
        val hasParagraphBreak: Boolean,
        val addressLineCount: Int,
        val destinationCueCount: Int,
        val timeLineCount: Int
    )

    private val pickupTags = listOf(
        "\u2B06\uFE0F車", "\u2B06\uFE0F", "\u2B06車", "\u2B06", "\uD83D\uDCCD", "\uD83D\uDEA9",
        "#上車點", "#上車", "這裡上車", "上車地點", "上車地址", "上車點", "上車", "上：", "上:",
        "⬆️車", "⬆️", "⬆車", "⬆"
    )

    private val destTags = listOf(
        "\u2B07\uFE0F車", "\u2B07\uFE0F", "\u2B07車", "\u2B07", "目的地", "這裡下車", "下車地點", "下車地址", "下車點",
        "下車", "下：", "下:", "⬇️車", "⬇️", "⬇車", "⬇", "🔽", "目的", "目地", "客下"
    )

    private val carCardKeywords = listOf("車號", "車型", "車牌", "車色", "優質司機", "司機：", "駕駛：", "車卡")
    private val carCardFieldRegex =
        Regex("(?m)^\\s*(?:司機|駕駛|駕駛人|車型|車款|車色|車號|車牌|電話|手機|禁菸|禁煙)\\s*[：:]")
    private val driverNumberLineRegex = Regex("(?m)^\\s*編號\\s*[：:]")
    private val licensePlateRegex = Regex("\\b[A-Z]{2,4}[-\\s]?\\d{3,4}\\b")
    private val hardCutPoints = listOf(
        "• • •", "🌈", "➸", "⌁⌁", "派車單", "(起始點)", "(終點)", "誠誠徵", "✖︎", "🔅", "👑",
        "𝓜𝓖", "𝓜𝓓", "♡", "🛞"
    )
    private val separatorRegex = "[-=➖━─—]{3,}".toRegex()
    private val timeRegex = "(\\d{1,2}[/：:]\\d{1,2}\\s*)?(\\d{1,2}[:：]\\d{2}|\\b\\d{4}\\b|(?<!\\d)\\d{1,2}\\s*(?:點|\\.)(?!\\d))".toRegex()
    private val labeledReservationTimeRegex =
        Regex("(?:預約時間|叫車時間|時間)\\s*[：:]\\s*((?:\\d{1,2}[/：:]\\d{1,2}\\s*)?(?:\\d{1,2}[:：]\\d{2}|\\b\\d{4}\\b|(?<!\\d)\\d{1,2}\\s*(?:點|\\.)(?!\\d)))")
    private val splitRegex = "(?m)\\n\\s*\\n|(?m)(?=^[GCMWKMＹＭA-Z][\\s\\u4e00-\\u9fa5\\d])|(?m)(?=^\\d{4}\\b)".toRegex()
    private val flowRegex = "(.{1,40}?)[\\t \\u3000]*(?:到|要去|前往|去下|要回|回到|搭到|坐到|乘到|去|->)[\\t \\u3000]*(.{1,40})".toRegex()
    private val selfAtFlowRegex =
        Regex("^(?:我我在|我人在|我在|人在)\\s*(.{2,48}?)[\\s，,]*(?:現在)?(?:需要)?(?:叫)?(?:一台|一部)?車?(?:帶我|載我)?(?:到|去|前往)\\s*(.{2,60})$")

    private val noiseKeywords = listOf(
        "回10%", "回15%", "回20%", "徵司機", "🈲", "走最短", "先收車資",
        "司機：", "駕駛：", "車號：", "Line名字", "整合單", "月費", "勿擅自未收款",
        "• • •", "🌈", "➸", "⌁⌁", "派車單", "喊單", "無條", "代號", "喊單請加上"
    )

    private val chatBlacklist = listOf(
        "你", "我", "他", "妳", "您", "通知", "告訴", "記得", "回報",
        "到了", "確認", "知道", "刷卡", "請拉", "叫車", "月費"
    )

    private val chatKeywords = listOf("通知", "告訴", "記得", "回報", "到了", "收到", "請拉", "刷卡")
    private val nonOrderKeywords = listOf("傳送了貼圖")
    private val strongLocationKeywords = listOf(
        "路", "街", "大道", "段", "號", "巷", "弄", "站", "機場", "航廈",
        "醫院", "診所", "小兒科", "大學", "學院", "科大", "家商", "高中", "國中", "小學",
        "飯店", "酒店", "旅館", "KTV", "錢櫃", "好樂迪", "星聚點",
        "水煙館", "表演廳", "宿舍", "社區", "市場", "夜市", "公園", "郵局", "派出所",
        "夜店", "酒吧", "餐酒館",
        "新光三越", "A11", "高島屋", "海巡署", "CLUB", "club",
        "UNIQLO",
        "板橋", "新店", "三重", "新莊", "中和", "永和", "蘆洲", "五股",
        "泰山", "淡水", "汐止", "林口", "土城", "萬華", "中山", "大同",
        "大安", "信義", "南港", "北投", "桃園", "樹林", "鶯歌", "內湖",
        "松山", "文山", "士林", "中壢"
    )
    private val addressKeywords = listOf(
        "路", "街", "大道", "段", "號", "區", "市", "站", "機場", "航廈",
        "大學", "學院", "科大", "校區", "國中", "高中", "小學",
        "醫院", "診所", "小兒科", "公園", "市場", "夜市", "宿舍", "男宿", "女宿", "校外宿", "郵局", "派出所",
        "宮", "廟", "殿", "寺", "旅館", "表演廳", "釣蝦場", "水煙館", "統領",
        "酒店", "飯店", "餐廳", "飲茶", "酒吧", "夜店", "餐酒館", "SPA", "足體", "全家", "長庚", "馬偕", "錢櫃", "好樂迪", "星聚點", "Singgo", "CLUB", "club",
        "UNIQLO",
        "享溫馨", "海底撈", "薇閤", "捷運", "高鐵", "火車站", "轉運站",
        "龍華", "板橋", "新店", "三重", "新莊", "中和", "永和", "蘆洲", "五股", "泰山",
        "淡水", "汐止", "林口", "土城", "萬華", "中山", "大同", "大安", "信義", "南港", "北投", "桃園",
        "樹林", "鶯歌", "內湖", "松山", "文山", "士林",
        "中壢",
        "晶華", "新光三越", "A11", "江月", "白宮", "沙灘", "溫泉", "度假村", "高島屋", "海巡署",
        "林森", "首席", "社區", "典華", "家商"
    )
    private val knownLandmarkAliases = listOf(
        "台北大巨蛋",
        "臺北大巨蛋",
        "遠雄大巨蛋",
        "大巨蛋",
        "大直美麗華",
        "美麗華百樂園",
        "台北101",
        "臺北101",
        "101大門",
        "101辦公大樓",
        "微風南山",
        "榮總中正樓",
        "白沙灣",
        "迎風溜冰場",
        "兒童新樂園",
        "科博館",
        "米蘭山莊",
        "宏國青山",
        "宏國青山社區",
        "WAVE夜店",
        "WAVECLUB",
        "WAVETAIPEI",
        "ATTWAVETAIPEI",
        "ATTUNIQLO",
        "AICLUB",
        "DDNIGHTCLUB",
        "RUFF",
        "大葉高島屋",
        "高島屋",
        "醒吾科大",
        "大都會廣場",
        "大都會廣",
        "夜花園",
        "金荷",
        "西門好聲音",
        "好聲音",
        "金城派出所",
        "國光派出所",
        "龜山民安郵局",
        "八里龍形郵局",
        "蘆竹海巡署",
        "花博公園圓山",
        "ATT4FUN",
        "山莊",
        "陽明山屋頂上",
        "屋頂上"
    )

    private val tamsuiJunjueAliases = listOf(
        "淡水尊爵",
        "尊爵KTV",
        "尊爵 KTV",
        "尊爵"
    )
    private val shortPoiAliases = setOf("101")

    fun isCarCard(text: String): Boolean = isCarCardNoise(text)

    fun splitNotificationMessage(rawText: String, rules: OrderParserRules = OrderParserRules()): List<String> {
        val baseText = cutHardTail(rawText).trim()
        if (baseText.isBlank()) return emptyList()
        if (isDriverReportNoise(baseText)) return emptyList()
        if (isCarCardNoise(baseText)) return emptyList()
        if (isIntegratedDispatchTemplateNoise(baseText)) return emptyList()

        val normalizedText = mergeDestinationContinuationBreaks(preNormalizeTags(baseText, rules)).trim()
        if (normalizedText.isBlank()) return emptyList()
        if (isDriverReportNoise(normalizedText)) return emptyList()
        if (isCarCardNoise(normalizedText)) return emptyList()
        if (isIntegratedDispatchTemplateNoise(normalizedText)) return emptyList()
        if (isPlainTwoAddressOrderByLayout(normalizedText)) return listOf(normalizedText)

        val pLabel = "(?:\\[P_TAG\\]|上車|上：|上:)".toRegex()
        val dLabel = "(?:\\[D_TAG\\]|下車|下：|下:)".toRegex()
        val hasRegular = pLabel.containsMatchIn(normalizedText) && dLabel.containsMatchIn(normalizedText)
        val hasFlow = flowRegex.containsMatchIn(normalizedText)
        val hasDenseIntegratedShape = hasDenseIntegratedShape(normalizedText)
        val isSinglePotentialOrder = !hasDenseIntegratedShape &&
            ((hasRegular && pLabel.findAll(normalizedText).count() == 1) ||
                (hasFlow && flowRegex.findAll(normalizedText).count() == 1))

        return if (isSinglePotentialOrder) {
            listOf(normalizedText)
        } else {
            val roughChunks = normalizedText.split(splitRegex)
                .map { it.trim() }
                .filter { it.isNotEmpty() }
                .ifEmpty { listOf(normalizedText) }
            mergeFinalStandaloneTimeChunk(roughChunks)
                .flatMap { splitDenseIntegratedChunk(it) }
        }
    }

    fun parseNotificationMessage(
        rawText: String,
        groupName: String = "",
        rules: OrderParserRules = OrderParserRules()
    ): List<ParsedOrder> {
        return splitNotificationMessage(rawText, rules)
            .filter { isLikelyOrder(it) }
            .map { parseOrder(it, groupName, rules, rawText) }
    }

    fun parseOrder(
        sourceText: String,
        groupName: String = "",
        rules: OrderParserRules = OrderParserRules(),
        evidenceText: String = sourceText
    ): ParsedOrder {
        val routeStopRemarks = extractRouteStopRemarks(sourceText)
            .ifEmpty { extractRouteStopRemarks(evidenceText) }
        val normalized = preNormalizeTags(sourceText, rules)
        val (cleanedText, filteredLines) = filterNoise(normalized, groupName, rules)
        if (cleanedText.isBlank()) {
            return ParsedOrder(
                sourceText = sourceText,
                cleanedText = "",
                pickup = PARSING_PICKUP,
                confidence = 0.0,
                failureReason = C_P2,
                filteredLines = filteredLines
            )
        }

        val mergedCleanedText = mergeAddressContinuationLines(cleanedText)
        val orderTime = extractOrderTime(mergedCleanedText)
        val lines = mergedCleanedText.lines().map { it.trim() }.filter { it.isNotEmpty() }
        val usedLineIndices = mutableSetOf<Int>()
        val matchedRules = mutableListOf<String>()
        val coordinatePickup = extractCoordinatePickup(cleanedText)

        var pickup: String? = null
        var destination = ""
        val destinationParts = mutableListOf<String>()

        fun appendDestination(candidate: String): Boolean {
            val clean = candidate.trim()
            if (clean.isBlank()) return false
            if (destinationParts.none { it == clean }) {
                destinationParts += clean
                destination = destinationParts.joinToString(" / ")
            }
            return true
        }

        val pLabel = "(?:\\[P_TAG\\]|上車|上：|上:)[：:●]?\\s*(.*)".toRegex()
        val dLabel = "(?:\\[D_TAG\\]|下車|下：|下:)[：:●]?\\s*(.*)".toRegex()

        lines.forEachIndexed { index, line ->
            val pMatch = pLabel.find(line)
            if (pMatch != null && pickup == null) {
                var candidate = extractTaggedValue(line, "[P_TAG]", pMatch.groupValues[1])
                if (
                    candidate.isNotBlank() &&
                    !isSelectableLocationLine(candidate) &&
                    !isKnownShortPoiAlias(candidate) &&
                    !isLikelyPickupPoiName(candidate) &&
                    !isUserVisiblePickupEvidence(candidate)
                ) candidate = ""
                if (candidate.isBlank()) {
                    val nextLine = lines.getOrNull(index + 1).orEmpty()
                    if (isSelectableLocationLine(nextLine) || isKnownShortPoiAlias(nextLine)) {
                        candidate = nextLine
                        usedLineIndices.add(index + 1)
                    }
                }
                if (candidate.isNotBlank()) {
                    pickup = candidate
                    usedLineIndices.add(index)
                    matchedRules.add("pickup_label")
                }
            }

            val dMatch = dLabel.find(line)
            if (dMatch != null) {
                val capturedDestination = dMatch.groupValues[1].trim()
                val destinationFromTrailingTag =
                    capturedDestination.isBlank() &&
                        line.contains("[D_TAG]") &&
                        line.substringBefore("[D_TAG]").trim().isNotBlank()
                var candidate = extractTaggedValue(line, "[D_TAG]", capturedDestination)
                if (candidate.isNotBlank() && !isSelectableDestinationLine(candidate)) candidate = ""
                if (candidate.isBlank()) {
                    val nextLine = lines.getOrNull(index + 1).orEmpty()
                    if (isSelectableDestinationLine(nextLine)) {
                        candidate = nextLine
                        usedLineIndices.add(index + 1)
                    }
                } else {
                    val nextLine = lines.getOrNull(index + 1).orEmpty()
                    if (
                        !usedLineIndices.contains(index + 1) &&
                        shouldAttachDestinationAddressLine(candidate, nextLine)
                    ) {
                        candidate = "$candidate $nextLine"
                        usedLineIndices.add(index + 1)
                        matchedRules.add("destination_landmark_address_continuation")
                    }
                }
                if (candidate.isNotBlank()) {
                    appendDestination(candidate)
                    if (pickup == null) {
                        val prefixPickup = line.substringBefore("[D_TAG]").trim()
                        val hasPreviousPickupEvidence = lines.take(index).withIndex().any { (previousIndex, previousLine) ->
                            !usedLineIndices.contains(previousIndex) && isPotentialPickupLine(previousLine)
                        }
                        val hasStandardPickupEvidence = isPotentialPickupLine(prefixPickup) ||
                            isAirportDropoffPickupCandidate(prefixPickup, candidate)
                        val hasPoiPickupEvidence = isLikelyPickupPoiName(prefixPickup)
                        if (
                            prefixPickup.isNotBlank() &&
                            !(destinationFromTrailingTag && hasPreviousPickupEvidence) &&
                            (hasStandardPickupEvidence || hasPoiPickupEvidence)
                        ) {
                            pickup = prefixPickup
                            matchedRules.add(
                                if (!hasStandardPickupEvidence && hasPoiPickupEvidence) {
                                    "inline_poi_pickup_before_destination_tag"
                                } else {
                                    "inline_pickup_before_destination_tag"
                                }
                            )
                        }
                    }
                    usedLineIndices.add(index)
                    matchedRules.add("destination_label")
                }
            }
        }

        if (pickup == null || destination.isEmpty()) {
            lines.forEachIndexed { index, line ->
                if (usedLineIndices.contains(index)) return@forEachIndexed
                if (isParentheticalRemarkLine(line)) return@forEachIndexed
                val flowLine = stripLeadingSpeakerPrefix(line)
                selfAtFlowRegex.find(flowLine)?.let { match ->
                    val pRaw = match.groupValues[1].trim()
                    val dRaw = match.groupValues[2].trim()
                    val pValid = isSelectableLocationLine(pRaw)
                    val dValid = isSelectableDestinationLine(dRaw)
                    var applied = false
                    if (pickup == null && pValid) {
                        pickup = pRaw
                        applied = true
                    }
                    if (destination.isEmpty() && dValid) {
                        appendDestination(dRaw)
                        applied = true
                    }
                    if (applied) {
                        usedLineIndices.add(index)
                        matchedRules.add("self_at_flow")
                        return@forEachIndexed
                    }
                }
                extractReservationPickupArrival(line, mergedCleanedText)?.let { pickupAddress ->
                    if (pickup == null) {
                        pickup = pickupAddress
                        usedLineIndices.add(index)
                        matchedRules.add("reservation_time_pickup_arrival")
                        return@forEachIndexed
                    }
                }
                flowRegex.find(flowLine)?.let { match ->
                    val pRaw = match.groupValues[1].trim()
                    val dRaw = match.groupValues[2].trim()
                    val pValid = isSelectableLocationLine(pRaw)
                    val pRawFlowValid = pValid || isRawFlowPickupEvidence(pRaw, dRaw)
                    val dValid = isSelectableDestinationLine(dRaw)
                    var applied = false
                    var rule = "flow_a_to_b"
                    if (pickup == null && pRawFlowValid) {
                        pickup = pRaw
                        applied = true
                        if (!pValid) rule = "raw_flow_pickup_to_destination"
                    }
                    if (destination.isEmpty() && dValid) {
                        appendDestination(dRaw)
                        applied = true
                    }
                    if (applied) {
                        usedLineIndices.add(index)
                        matchedRules.add(rule)
                    }
                }
            }
        }

        if (pickup == null) {
            for (i in lines.indices) {
                if (usedLineIndices.contains(i)) continue
                val visiblePickupCandidate = stripLeadingSpeakerPrefix(lines[i]).substringBefore("[D_TAG]").trim()
                val hasExplicitDestinationEvidence = destination.isNotBlank() ||
                    lines.any { it.contains("[D_TAG]") || isDestinationCueLine(it) }
                if (isPotentialPickupLine(lines[i]) ||
                    (
                        coordinatePickup == null &&
                            hasExplicitDestinationEvidence &&
                            isUserVisiblePickupEvidence(visiblePickupCandidate)
                    )
                ) {
                    pickup = if (isPotentialPickupLine(lines[i])) lines[i] else visiblePickupCandidate
                    usedLineIndices.add(i)
                    matchedRules.add(
                        if (isPotentialPickupLine(lines[i])) {
                            "first_address_line"
                        } else {
                            "pickup_text_before_destination"
                        }
                    )
                    break
                }
            }
        }

        if (pickup == null && coordinatePickup != null) {
            pickup = coordinatePickup.displayLabel
            coordinatePickup.lineIndex?.let { usedLineIndices.add(it) }
            matchedRules.add("pickup_coordinate")
        }

        if (destination.isEmpty()) {
            for (i in lines.indices) {
                if (usedLineIndices.contains(i)) continue
                if (pickup != null && isStandaloneDestinationCue(lines[i])) {
                    val nextLine = lines.getOrNull(i + 1).orEmpty()
                    if (!usedLineIndices.contains(i + 1) && isSelectableDestinationLine(nextLine)) {
                        appendDestination(nextLine)
                        usedLineIndices.add(i)
                        usedLineIndices.add(i + 1)
                        matchedRules.add("destination_cue_next_line")
                        break
                    }
                }
                val destinationOnly = extractDestinationCueValue(lines[i])
                if (pickup != null && destinationOnly.isNotBlank() && isSelectableDestinationLine(destinationOnly)) {
                    appendDestination(destinationOnly)
                    usedLineIndices.add(i)
                    matchedRules.add("destination_cue_line")
                    break
                }
                if (isSelectableLocationLine(lines[i])) {
                    appendDestination(lines[i])
                    usedLineIndices.add(i)
                    matchedRules.add("second_address_line")
                    break
                }
            }
        }

        val remarks = lines.filterIndexed { index, line ->
            val isUsed = usedLineIndices.contains(index)
            val isTimeLine = orderTime.isNotEmpty() && isOrderTimeLine(line, orderTime)
            !isUsed && !isTimeLine
        }.joinToString(" ")

        val normPickup = normalizeLocation(pickup ?: PARSING_PICKUP)
        val rawNormDest = normalizeLocation(destination)
        val (splitDest, destRemark) = splitDestinationRemark(rawNormDest)
        val normDest = splitDest
        val embeddedRouteStopRemarks = if (routeStopRemarks.isEmpty()) {
            extractEmbeddedRouteStopRemarks(mergedCleanedText, normPickup)
        } else {
            emptyList()
        }
        val baseRemarkSource = listOf(
            remarks,
            destRemark
        ).map { it.trim() }
            .filter { it.isNotBlank() }
            .distinct()
            .joinToString(" ")
        val cleanedBaseRemarks = filterNoise(baseRemarkSource, rules = rules).first
        val normRemarks = listOf(cleanedBaseRemarks)
            .plus(routeStopRemarks)
            .plus(embeddedRouteStopRemarks)
            .map { normalizeRemarkForDisplay(it) }
            .filter { it.isNotBlank() }
            .distinct()
            .joinToString(" ")
        val confidence = calculateConfidence(normPickup, normDest, matchedRules)
        val distinctRules = matchedRules.distinct()
        val failureReason = when {
            normPickup == PARSING_PICKUP || normPickup.isBlank() -> C_P0
            coordinatePickup != null && normPickup == coordinatePickup.displayLabel -> null
            distinctRules.contains("raw_flow_pickup_to_destination") -> null
            distinctRules.contains("pickup_label") && isUserVisiblePickupEvidence(normPickup) -> null
            distinctRules.contains("pickup_text_before_destination") && isUserVisiblePickupEvidence(normPickup) -> null
            !isLikelyAddress(normPickup) && !isKnownShortPoiAlias(normPickup) && !isLikelyPickupPoiName(normPickup) -> C_P1
            else -> null
        }
        val landmarkNavigationTarget = resolveKnownLandmarkNavigationTarget(normPickup, lines, usedLineIndices)
        val dropoffCandidates = buildDropoffCandidates(destinationParts, distinctRules)
        val pickupConfidence = estimatePickupConfidence(
            pickup = normPickup,
            failureReason = failureReason,
            matchedRules = distinctRules,
            hasCoordinatePickup = coordinatePickup != null
        )
        val dropoffConfidence = combineDropoffConfidence(dropoffCandidates)
        val riskFlags = buildRiskFlags(
            sourceText = sourceText,
            normPickup = normPickup,
            normDest = normDest,
            failureReason = failureReason,
            pickupConfidence = pickupConfidence,
            dropoffConfidence = dropoffConfidence,
            dropoffCandidates = dropoffCandidates
        )

        return ParsedOrder(
            sourceText = sourceText,
            cleanedText = mergedCleanedText,
            pickup = normPickup,
            destination = normDest,
            remarks = normRemarks,
            orderTime = orderTime,
            confidence = confidence,
            failureReason = failureReason,
            matchedRules = distinctRules,
            filteredLines = filteredLines,
            pickupLat = coordinatePickup?.lat,
            pickupLng = coordinatePickup?.lng,
            pickupNavigationTarget = coordinatePickup?.navigationTarget ?: landmarkNavigationTarget,
            pickupConfidence = pickupConfidence,
            dropoffConfidence = dropoffConfidence,
            riskFlags = riskFlags,
            dropoffCandidates = dropoffCandidates
        )
    }

    fun parseTagMessage(text: String, userTag: String): ParsedOrder {
        val pickup = text.substringAfter(userTag).trim().ifEmpty { "狀態變更" }
        return ParsedOrder(
            sourceText = text,
            cleanedText = text.trim(),
            pickup = normalizeLocation(pickup),
            confidence = 1.0,
            matchedRules = listOf("user_tag")
        )
    }

    private fun preNormalizeTags(input: String, rules: OrderParserRules): String {
        var text = input
        val paymentBeforeDropoffToken = "__PAYMENT_BEFORE_DROPOFF__"
        val paymentBeforeDropoffPhrases = listOf("下車前轉帳", "下車前轉", "下車前匯款", "下車前付款", "下車前付")
        paymentBeforeDropoffPhrases.forEach { phrase ->
            text = text.replace(phrase, paymentBeforeDropoffToken)
        }
        text = text.replace(Regex("(?m)^\\s*(?:搭到|坐到|乘到)\\s*"), "[D_TAG]")
        text = text.replace(Regex("(?m)^\\s*暫停點\\s*[：:]\\s*(.+)$"), "備註：暫停點 $1")
        text = text.replace(
            Regex("(?m)^(\\s*[TＴtｔ]\\s*(?:\\d{4}|\\d{1,2}[:：]\\d{2})?\\s*[^\\n-]*?(?:路|街|大道|段|巷|弄|號)[^\\n-]*?)-\\s*((?:台北|臺北|北市|新北|桃園|基隆|板橋|新店|三重|新莊|中和|永和|蘆洲|五股|泰山|淡水|汐止|林口|土城|萬華|中山|大安|信義|南港|北投|松山|文山|士林|中壢)(?:區|市|縣)?)\\s*$"),
            "$1[D_TAG]$2"
        )
        (pickupTags + rules.dynamicPickupTags).forEach { tag ->
            if (tag.isNotBlank()) text = text.replace(tag, "[P_TAG]")
        }
        (destTags + rules.dynamicDestTags).forEach { tag ->
            if (tag.isNotBlank()) text = text.replace(tag, "[D_TAG]")
        }
        text = text.replace(paymentBeforeDropoffToken, "下車前轉帳")
        text = text.replace(Regex("(\\[P_TAG\\][ \\t　]*){2,}"), "[P_TAG]")
        text = text.replace(Regex("(\\[D_TAG\\][ \\t　]*){2,}"), "[D_TAG]")
        return text
    }

    private fun mergeDestinationContinuationBreaks(input: String): String {
        return input.replace(
            Regex("\\n\\s*\\n(?=\\s*(?:\\[D_TAG\\]|到[：:]?|接到|前往|去下)\\s*\\S+)"),
            "\n"
        )
    }

    private fun mergeAddressContinuationLines(input: String): String {
        val lines = input.lines()
        if (lines.size < 2) return input

        val merged = mutableListOf<String>()
        var index = 0
        while (index < lines.size) {
            val current = lines[index].trimEnd()
            val next = lines.getOrNull(index + 1)?.trim().orEmpty()
            if (next.isNotBlank() && isAddressContinuationStart(current) && isAddressContinuationTail(next)) {
                merged += current + next
                index += 2
            } else {
                merged += lines[index]
                index += 1
            }
        }
        return merged.joinToString("\n")
    }

    private fun isAddressContinuationStart(line: String): Boolean {
        val normalized = normalizeLocation(line)
        if (normalized.isBlank()) return false
        if (normalized.contains("[D_TAG]") || normalized.contains("[P_TAG]")) return false
        return Regex("(?:路|街|大道|段)$").containsMatchIn(normalized)
    }

    private fun isAddressContinuationTail(line: String): Boolean {
        val normalized = normalizeLocation(line)
        if (normalized.isBlank()) return false
        if (normalized.contains("[D_TAG]") || normalized.contains("[P_TAG]")) return false
        return Regex("^\\d{1,5}\\s*(?:巷|弄|號|号|之|-|－)").containsMatchIn(normalized)
    }

    private fun mergeFinalStandaloneTimeChunk(chunks: List<String>): List<String> {
        if (chunks.size < 2) return chunks
        val last = chunks.last().trim()
        if (!isStandaloneTimeLine(last)) return chunks

        val previous = chunks[chunks.lastIndex - 1]
        val previousLines = previous.lines().map { it.trim() }.filter { it.isNotEmpty() }
        val hasPickup = previousLines.any { isPotentialPickupLine(it) }
        val hasDestination = previousLines.any { isDestinationCueLine(it) }
        if (!hasPickup || !hasDestination) return chunks

        return chunks.dropLast(2) + "${previous.trimEnd()}\n$last"
    }

    private fun cutHardTail(rawText: String): String {
        var baseText = rawText
        hardCutPoints.forEach { point ->
            if (baseText.contains(point)) baseText = baseText.substringBefore(point)
        }
        val mentionIndex = baseText.indexOf('@')
        if (mentionIndex == 0) return ""
        if (mentionIndex > 0) baseText = baseText.substring(0, mentionIndex)
        return baseText
    }

    private fun isDriverReportNoise(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        val hasMention = compact.contains("@")
        val hasMwHeader = compact.contains("MW市區單")
        val mentionsDispatcher = Regex("@[^\\s\\n]{0,12}派單|@派單").containsMatchIn(text)
        val hasArrowTag = text.contains("⬆") || text.contains("⬇") || text.contains("[P_TAG]") || text.contains("[D_TAG]")
        val hasDriverReportFields =
            (compact.contains("上車:") || compact.contains("上車：")) &&
            (compact.contains("目地:") || compact.contains("目地：") || compact.contains("目的地:") || compact.contains("目的地：")) &&
            (compact.contains("時間:") || compact.contains("時間：")) &&
            (compact.contains("日期:") || compact.contains("日期："))
        return (hasMention && hasMwHeader && hasDriverReportFields) ||
            (mentionsDispatcher && hasArrowTag)
    }

    private fun isIntegratedDispatchTemplateNoise(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        val unspecifiedPickupTemplate = Regex(
            "(?:客\\[P_TAG\\]|客上)(?:未.{0,3}定|無指定)請(?:導航|走)(?:最短|最短路線)"
        )
        val hasTemplatePickup =
            unspecifiedPickupTemplate.containsMatchIn(compact)
        val hasTemplateDropoff =
            compact.contains("客[D_TAG]請主動私回金") ||
                compact.contains("客下請主動私回金") ||
                compact.contains("客下回金主動私訊")
        val hasPromoOrFare =
            compact.contains("回金") ||
                compact.contains("免回金") ||
                compact.contains("誠徵優質司機") ||
                compact.contains("月費") ||
                Regex("\\d+%|⇪%|⇧%").containsMatchIn(compact)
        if (!hasTemplatePickup || !hasTemplateDropoff || !hasPromoOrFare) return false

        val residue = text.lines()
            .map { it.trim() }
            .filter { it.isNotBlank() }
            .filterNot { line ->
                val lineCompact = line.replace("\\s+".toRegex(), "")
                unspecifiedPickupTemplate.containsMatchIn(lineCompact) ||
                    lineCompact.contains("請主動私回金") ||
                    lineCompact.contains("回金主動私訊") ||
                    lineCompact.contains("免回金") ||
                    lineCompact.contains("誠徵優質司機") ||
                    Regex("\\d+%|⇪%|⇧%|🈚️|🈚").containsMatchIn(lineCompact) ||
                    separatorRegex.containsMatchIn(line)
            }
            .joinToString("\n")
        return !hasStrongLocationEvidence(residue) && !flowRegex.containsMatchIn(residue)
    }

    private fun isCarCardNoise(text: String): Boolean {
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        val compact = text.replace("\\s+".toRegex(), "")
        val orderCueText = text.replace(Regex("請準時上車|準時上車"), "")
        val hasOrderCue =
            orderCueText.contains("[P_TAG]") ||
            orderCueText.contains("[D_TAG]") ||
            orderCueText.contains("上車") ||
            orderCueText.contains("下車") ||
            orderCueText.contains("目地") ||
            orderCueText.contains("目的") ||
            orderCueText.contains("⬆") ||
            orderCueText.contains("⬇") ||
            orderCueText.contains("📍")
        val fieldLineCount = lines.count { carCardFieldRegex.containsMatchIn(it) }
        val keywordCount = carCardKeywords.count { compact.contains(it.replace("\\s+".toRegex(), "")) }
        val hasPlate = licensePlateRegex.containsMatchIn(text)
        val hasDriverNumberTemplate = (driverNumberLineRegex.containsMatchIn(text) || Regex("編號\\s*[：:]\\s*\\d+").containsMatchIn(text)) &&
            (compact.contains("Ⓜ") || compact.contains("𝓜") || compact.contains("ღ") || compact.contains("•••"))
        val explicitCard = compact.contains("車卡") && (fieldLineCount >= 1 || hasPlate)
        val sharedRideCard = compact.contains("共乘資訊") && keywordCount >= 2
        val denseFieldCard = keywordCount >= 4
        val structuredCard = fieldLineCount >= 2 || (keywordCount >= 3 && hasPlate) || sharedRideCard || denseFieldCard
        return !hasOrderCue && (explicitCard || structuredCard || hasDriverNumberTemplate)
    }

    private fun filterNoise(
        text: String,
        groupName: String = "",
        rules: OrderParserRules = OrderParserRules()
    ): Pair<String, List<String>> {
        var cleaned = text
        rules.dynamicNoiseRegex?.let { regex ->
            cleaned = cleaned.replace(regex, "")
        }

        val isMW = groupName.contains("MW", ignoreCase = true)
        val filteredLines = mutableListOf<String>()
        val resultLines = cleaned.lines().map { it.trim() }.filter { line ->
            if (line.isEmpty()) return@filter false
            val hasKeyword = noiseKeywords.any { line.contains(it) }
            val hasSeparator = !isMW && separatorRegex.containsMatchIn(line)

            if (hasKeyword || hasSeparator) {
                filteredLines.add(line)
                false
            } else {
                true
            }
        }

        return resultLines.joinToString("\n") to filteredLines
    }

    private fun extractTaggedValue(line: String, tag: String, capturedValue: String): String {
        val captured = capturedValue.trim()
        val candidate = if (captured.isNotEmpty()) {
            captured
        } else {
            line.substringBefore(tag).substringBefore("上車").substringBefore("下車").trim()
        }
        return sanitizeTaggedLocationCandidate(candidate)
    }

    private fun sanitizeTaggedLocationCandidate(value: String): String {
        var text = value.trim()
        listOf("[D_TAG]", "[P_TAG]").forEach { marker ->
            val index = text.indexOf(marker)
            if (index > 0) text = text.substring(0, index).trim()
        }
        text = text.replace(Regex("[（(]\\s*(?:請司機|司機|請停|停車|麻煩|請於|請在).*?$"), "").trim()
        return text.trim('，', ',', '。', '、', '：', ':', '●', ' ')
    }

    private fun extractOrderTime(content: String): String {
        labeledReservationTimeRegex.find(content)?.let { return normalizeOrderTimeValue(it.groupValues[1]) }
        return timeRegex.find(content)?.value?.let { normalizeOrderTimeValue(it) } ?: ""
    }

    private fun normalizeOrderTimeValue(raw: String): String {
        var text = raw.trim()
        text = text.replace(Regex("\\s+"), " ")
        text = text.replace(Regex("\\s*點"), ":00")
        if (Regex("^\\d{1,2}\\.$").matches(text)) {
            text = text.dropLast(1) + ":00"
        }
        return text
    }

    private fun isOrderTimeLine(line: String, orderTime: String): Boolean {
        if (line.contains(orderTime)) return true
        return extractOrderTime(line) == orderTime
    }

    private fun extractCoordinatePickup(content: String): CoordinatePickup? {
        val lines = content.lines().map { it.trim() }
        val coordinateRegex = Regex("(-?\\d{1,2}\\.\\d{4,})\\s*[,，]\\s*(-?\\d{2,3}\\.\\d{4,})")

        lines.forEachIndexed { index, line ->
            val match = coordinateRegex.find(line) ?: return@forEachIndexed
            val lat = match.groupValues[1].toDoubleOrNull() ?: return@forEachIndexed
            val lng = match.groupValues[2].toDoubleOrNull() ?: return@forEachIndexed
            if (!isTaiwanCoordinate(lat, lng)) return@forEachIndexed

            val sameLinePrefix = normalizeCoordinateAreaLabel(line.substring(0, match.range.first))
            val previousLine = lines.take(index).lastOrNull { candidate ->
                val normalized = normalizeCoordinateAreaLabel(candidate)
                normalized.isNotBlank() && !isHeaderOrPlaceholder(normalized) && !isStandaloneTimeLine(normalized)
            }.orEmpty()
            val previousPrefix = normalizeCoordinateAreaLabel(previousLine)
            val label = (sameLinePrefix.ifBlank { previousPrefix }).ifBlank { "座標" }
            val display = if (label == "座標") label else "$label 座標"
            return CoordinatePickup(lat, lng, display, index)
        }

        return null
    }

    private fun isTaiwanCoordinate(lat: Double, lng: Double): Boolean {
        return lat in 20.0..26.5 && lng in 118.0..123.5
    }

    private fun normalizeCoordinateAreaLabel(raw: String): String {
        var text = raw.trim()
        text = text.replace(Regex("導航|座標|位置|定位|地圖|Google|google|maps?", RegexOption.IGNORE_CASE), "")
        text = text.replace(Regex("[🗺️📍🚩,，:：；;()（）\\[\\]{}]"), " ")
        text = text.replace(Regex("\\s+"), " ").trim()
        text = normalizeLocation(text)
        return text.trim()
    }

    private fun extractDestinationCueValue(line: String): String {
        val trimmed = line.trim()
        val match = Regex("^(?:到|要到|送到|接到|前往|去下|搭到|坐到|乘到)\\s*(.+)$").find(trimmed)
        return match?.groupValues?.getOrNull(1)?.trim().orEmpty()
    }

    private fun isStandaloneDestinationCue(line: String): Boolean {
        val compact = line.trim().trim('：', ':', '，', ',', '。', '、')
        return compact in setOf("到", "要到", "送到", "接到", "前往", "去下", "搭到", "坐到", "乘到")
    }

    private fun buildLineBreakProfile(text: String): LineBreakProfile {
        val rawLines = text.replace("\r\n", "\n").replace('\r', '\n').split('\n')
        var currentBlankRun = 0
        var maxBlankRun = 0
        rawLines.forEach { line ->
            if (line.trim().isBlank()) {
                currentBlankRun += 1
                maxBlankRun = maxBlankRun.coerceAtLeast(currentBlankRun)
            } else {
                currentBlankRun = 0
            }
        }
        val contentLines = rawLines.map { it.trim() }.filter { it.isNotEmpty() }
        return LineBreakProfile(
            lineCount = contentLines.size,
            blankLineCount = rawLines.count { it.trim().isBlank() },
            maxBlankRun = maxBlankRun,
            hasParagraphBreak = maxBlankRun > 0,
            addressLineCount = contentLines.count {
                !isPlainTwoAddressRemarkLine(it) &&
                    !isRouteStopLine(it) &&
                    (isPotentialPickupLine(it) || isSelectableLocationLine(it))
            },
            destinationCueCount = contentLines.count { isDestinationCueLine(it) },
            timeLineCount = contentLines.count {
                val orderTime = extractOrderTime(it)
                isStandaloneTimeLine(it) || (orderTime.isNotEmpty() && isOrderTimeLine(it, orderTime))
            }
        )
    }

    private fun isPlainTwoAddressOrderByLayout(text: String): Boolean {
        val profile = buildLineBreakProfile(text)
        if (profile.hasParagraphBreak || profile.blankLineCount > 0 || profile.maxBlankRun > 0) return false
        if (profile.lineCount !in 2..4) return false
        if (profile.addressLineCount != 2) return false
        if (profile.destinationCueCount != 0) return false
        if (profile.timeLineCount != 0) return false
        if (Regex("\\[P_TAG\\]|\\[D_TAG\\]|上車|下車|目地|目的地|⬆|⬇").containsMatchIn(text)) return false

        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (lines.size < 2) return false
        val firstTwoAreAddresses = lines.take(2).all { line ->
            !isRouteStopLine(line) && (isPotentialPickupLine(line) || isSelectableLocationLine(line))
        }
        if (!firstTwoAreAddresses) return false
        val tailLines = lines.drop(2)
        if (tailLines.any {
                !isPlainTwoAddressRemarkLine(it) &&
                    (isPotentialPickupLine(it) || isSelectableLocationLine(it) || isDestinationCueLine(it))
            }
        ) {
            return false
        }
        return tailLines.all { isPlainTwoAddressRemarkLine(it) }
    }

    private fun isPlainTwoAddressRemarkLine(line: String): Boolean {
        val normalized = normalizeLocation(line)
        val compact = normalized.replace("\\s+".toRegex(), "")
        if (compact.isBlank()) return false
        if (isStandaloneTimeLine(compact)) return false
        if (isRemarkTail(compact) || isContinuationOnlyRemarkLine(compact)) return true
        if (Regex("^(?:走|行經|經由).{1,12}(?:路|街|大道|橋|隧道|高架|快速道路)$").containsMatchIn(compact)) {
            return true
        }
        if (Regex("^(?:無菸|無菸車|禁菸|禁菸車|禁煙|禁煙車)$").matches(compact)) return true
        return Regex("^(?:\\d+人|[一二三四五六七八九十兩]+人|\\d+件行李|無行李|有行李)").containsMatchIn(compact)
    }

    private fun hasDenseIntegratedShape(text: String): Boolean {
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (lines.size < 3) return false

        val pickupLineCount = lines.count { !isRouteStopLine(it) && isPotentialPickupLine(it) }
        val destinationCueCount = lines.count { isDestinationCueLine(it) }
        if (pickupLineCount >= 2 && destinationCueCount >= 2) return true

        var pickupCandidatesBeforeFirstDestination = 0
        lines.forEach { line ->
            if (isDestinationCueLine(line)) {
                return pickupCandidatesBeforeFirstDestination >= 2
            }
            if (!isRouteStopLine(line) && isPotentialPickupLine(line)) {
                pickupCandidatesBeforeFirstDestination += 1
            }
        }

        return pickupLineCount >= 3
    }

    private fun splitDenseIntegratedChunk(chunk: String): List<String> {
        val lines = chunk.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (lines.size < 3) return listOf(chunk)

        val strongAddressLines = lines.filter { !isRouteStopLine(it) && isPotentialPickupLine(it) }
        val destinationCueCount = lines.count { isDestinationCueLine(it) }
        if (strongAddressLines.size < 3 && !(strongAddressLines.size >= 2 && destinationCueCount >= 2)) {
            return listOf(chunk)
        }

        val chunks = mutableListOf<MutableList<String>>()
        var current = mutableListOf<String>()
        var pendingTime = ""
        lines.forEachIndexed { index, line ->
            when {
                isStandaloneTimeLine(line) -> {
                    val isLastLine = index == lines.lastIndex
                    val currentHasDestination = current.any { isDestinationCueLine(it) }
                    if (isLastLine && currentHasDestination) {
                        current += line
                    } else {
                        if (current.isNotEmpty()) chunks += current
                        current = mutableListOf(line)
                        pendingTime = ""
                    }
                }
                !isRouteStopLine(line) && isPotentialPickupLine(line) -> {
                    val previousDestination = current.lastOrNull()
                        ?.let { destinationCueValueForContinuation(it) }
                        .orEmpty()
                    if (previousDestination.isNotBlank() && shouldAttachDestinationAddressLine(previousDestination, line)) {
                        current += line
                        pendingTime = ""
                        return@forEachIndexed
                    }
                    val currentHasPickup = current.any { isPotentialPickupLine(it) }
                    if (currentHasPickup) {
                        chunks += current
                        current = mutableListOf()
                    }
                    if (pendingTime.isNotBlank()) current += pendingTime
                    current += line
                    pendingTime = ""
                }
                isDestinationCueLine(line) -> {
                    if (current.isNotEmpty()) current += line
                }
                current.isNotEmpty() -> current += line
            }
        }
        if (current.isNotEmpty()) chunks += current

        return if (chunks.size >= 2) chunks.map { it.joinToString("\n") } else listOf(chunk)
    }

    private fun destinationCueValueForContinuation(line: String): String {
        val tagMatch = Regex("(?:\\[D_TAG\\]|下車|下：|下:)[：:●]?\\s*(.*)").find(line)
        if (tagMatch != null) {
            return sanitizeTaggedLocationCandidate(tagMatch.groupValues[1])
        }
        return extractDestinationCueValue(line)
    }

    private fun shouldAttachDestinationAddressLine(destinationCandidate: String, nextLine: String): Boolean {
        val destination = normalizeLocation(destinationCandidate)
        val next = normalizeLocation(nextLine)
        if (destination.isBlank() || next.isBlank()) return false
        if (isGenericDistrictOnly(destination)) return false
        if (!isSelectableDestinationLine(destination)) return false
        if (!isSelectableLocationLine(next)) return false
        if (hasSpecificStreetAddressShape(destination)) return false
        if (!hasSpecificStreetAddressShape(next)) return false
        return true
    }

    private fun hasSpecificStreetAddressShape(text: String): Boolean {
        val normalized = normalizeLocation(text)
        return Regex("(路|街|大道).{0,24}(段|巷|弄|號)").containsMatchIn(normalized) ||
            Regex("(市|縣).{0,10}(區|鄉|鎮|市).{0,28}(路|街|大道|段|巷|弄|號)").containsMatchIn(normalized)
    }

    private fun buildDropoffCandidates(
        destinationParts: List<String>,
        matchedRules: List<String>
    ): List<DropoffCandidate> {
        return destinationParts
            .mapNotNull { raw ->
                val normalized = normalizeLocation(raw)
                val (text, _) = splitDestinationRemark(normalized)
                val clean = text.trim()
                if (clean.isBlank()) {
                    null
                } else {
                    DropoffCandidate(
                        text = clean,
                        confidence = estimateDropoffCandidateConfidence(clean, matchedRules),
                        sourceRule = dropoffCandidateSourceRule(clean, matchedRules)
                    )
                }
            }
            .distinctBy { it.text }
    }

    private fun estimatePickupConfidence(
        pickup: String,
        failureReason: String?,
        matchedRules: List<String>,
        hasCoordinatePickup: Boolean
    ): EvidenceConfidence {
        if (pickup.isBlank() || pickup == PARSING_PICKUP || failureReason == C_P0) {
            return EvidenceConfidence.NONE
        }
        if (failureReason != null) return EvidenceConfidence.LOW
        if (hasCoordinatePickup) return EvidenceConfidence.HIGH
        if (matchedRules.any {
                it in setOf(
                    "pickup_label",
                    "self_at_flow",
                    "flow_a_to_b",
                    "raw_flow_pickup_to_destination",
                    "inline_pickup_before_destination_tag",
                    "inline_poi_pickup_before_destination_tag",
                    "reservation_time_pickup_arrival",
                    "pickup_text_before_destination"
                )
            }) {
            return EvidenceConfidence.HIGH
        }
        if (matchedRules.contains("first_address_line") || isLikelyAddress(pickup)) {
            return EvidenceConfidence.MEDIUM
        }
        return EvidenceConfidence.LOW
    }

    private fun estimateDropoffCandidateConfidence(
        dropoff: String,
        matchedRules: List<String>
    ): EvidenceConfidence {
        if (dropoff.isBlank()) return EvidenceConfidence.NONE
        if (
            matchedRules.contains("destination_landmark_address_continuation") &&
            hasSpecificStreetAddressShape(dropoff)
        ) {
            return EvidenceConfidence.MEDIUM
        }
        if (hasSpecificStreetAddressShape(dropoff)) return EvidenceConfidence.HIGH
        if (isGenericDistrictOnly(dropoff)) return EvidenceConfidence.MEDIUM
        if (isLikelyAddress(dropoff) || isSelectableDestinationLine(dropoff)) return EvidenceConfidence.MEDIUM
        return EvidenceConfidence.LOW
    }

    private fun dropoffCandidateSourceRule(
        dropoff: String,
        matchedRules: List<String>
    ): String {
        return when {
            matchedRules.contains("destination_landmark_address_continuation") &&
                hasSpecificStreetAddressShape(dropoff) -> "destination_landmark_address_continuation"
            matchedRules.contains("destination_label") -> "destination_label"
            matchedRules.contains("destination_cue_line") -> "destination_cue_line"
            matchedRules.contains("destination_cue_next_line") -> "destination_cue_next_line"
            matchedRules.contains("second_address_line") -> "second_address_line"
            matchedRules.contains("flow_a_to_b") -> "flow_a_to_b"
            matchedRules.contains("self_at_flow") -> "self_at_flow"
            else -> matchedRules.firstOrNull().orEmpty()
        }
    }

    private fun combineDropoffConfidence(candidates: List<DropoffCandidate>): EvidenceConfidence {
        if (candidates.isEmpty()) return EvidenceConfidence.NONE
        val confidences = candidates.map { it.confidence }
        return when {
            confidences.any { it == EvidenceConfidence.NONE } -> EvidenceConfidence.NONE
            confidences.any { it == EvidenceConfidence.LOW } -> EvidenceConfidence.LOW
            confidences.any { it == EvidenceConfidence.MEDIUM } -> EvidenceConfidence.MEDIUM
            else -> EvidenceConfidence.HIGH
        }
    }

    private fun buildRiskFlags(
        sourceText: String,
        normPickup: String,
        normDest: String,
        failureReason: String?,
        pickupConfidence: EvidenceConfidence,
        dropoffConfidence: EvidenceConfidence,
        dropoffCandidates: List<DropoffCandidate>
    ): List<OrderRiskFlag> {
        val flags = mutableListOf<OrderRiskFlag>()
        if (failureReason == C_P0) flags += OrderRiskFlag.R1
        if (pickupConfidence == EvidenceConfidence.NONE || pickupConfidence == EvidenceConfidence.LOW) {
            flags += OrderRiskFlag.R2
        }
        if (dropoffCandidates.isEmpty()) flags += OrderRiskFlag.R3
        if (dropoffConfidence == EvidenceConfidence.LOW) flags += OrderRiskFlag.R4
        if (normDest.isNotBlank()) flags += OrderRiskFlag.R5
        if (dropoffCandidates.size > 1) flags += OrderRiskFlag.R6
        if (
            sourceText.contains("...") ||
            sourceText.contains("…") ||
            hasTruncatedNotificationShape(sourceText, normPickup, dropoffCandidates)
        ) {
            flags += OrderRiskFlag.R7
        }
        if (hasDenseIntegratedShape(sourceText) && !hasSingleExplicitPickupDestinationPair(sourceText)) {
            flags += OrderRiskFlag.R8
        }
        if (flags.any {
                it in setOf(
                    OrderRiskFlag.R1,
                    OrderRiskFlag.R2,
                    OrderRiskFlag.R4,
                    OrderRiskFlag.R7
                )
            }) {
            flags += OrderRiskFlag.R9
        }
        return flags.distinct()
    }

    private fun hasTruncatedNotificationShape(
        sourceText: String,
        normPickup: String,
        dropoffCandidates: List<DropoffCandidate>
    ): Boolean {
        val text = sourceText.trim()
        if (text.isBlank()) return false
        val danglingDestinationCue = Regex(
            "(?m)(?:\\[D_TAG\\]|目地|目的地|目的|下車)[：:\\s]*(?:下|地|[一-龥]{1,2})\\s*$"
        ).containsMatchIn(text) || Regex("(?m)^\\s*(?:下|地)\\s*$").containsMatchIn(text)
        if (danglingDestinationCue) {
            val hasUsableDropoffEvidence = dropoffCandidates.any {
                it.text.isNotBlank() && it.confidence != EvidenceConfidence.NONE
            }
            if (!hasUsableDropoffEvidence) return true
        }

        val hasPickupCue = Regex("\\[P_TAG\\]|上車|叫車地點|上車地點").containsMatchIn(text)
        if (dropoffCandidates.isEmpty() && hasPickupCue && !hasCompletePickupEvidence(normPickup)) {
            return true
        }

        return false
    }

    private fun hasCompletePickupEvidence(pickup: String): Boolean {
        val normalized = normalizeLocation(pickup)
        return Regex("號|巷|弄|站|火車站|機場|航廈|社區|醫院|診所|學校|大學|飯店|酒店|KTV|護專")
            .containsMatchIn(normalized)
    }

    private fun hasSingleExplicitPickupDestinationPair(text: String): Boolean {
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        val pickupLabelCount = lines.count {
            Regex("(?:\\[P_TAG\\]|^\\s*(?:這裡上車|上車|上車地點|上車地址|上車點|上：|上:))").containsMatchIn(it)
        }
        val destinationLabelCount = lines.count {
            Regex("(?:\\[D_TAG\\]|^\\s*(?:這裡下車|下車|下車地點|下車地址|下車點|目地|目的地|目的|下：|下:))")
                .containsMatchIn(it)
        }
        return pickupLabelCount == 1 && destinationLabelCount == 1
    }

    private fun isPotentialPickupLine(line: String): Boolean {
        if (isRouteStopLine(line)) return false
        if (isArrowRouteStopLine(line)) return false
        if (isDestinationCueLine(line)) return false
        if (isParentheticalRemarkLine(line)) return false
        if (isReservationHeaderOnlyLine(line)) return false
        val candidate = line.substringBefore("[D_TAG]").trim()
        val hasContextualShortPoi = hasFleetPickupPrefix(candidate) && isKnownShortPoiAlias(candidate)
        return (isLikelyAddress(candidate) || hasContextualShortPoi) && !isGenericDistrictOnly(candidate)
    }

    private fun isUserVisiblePickupEvidence(text: String): Boolean {
        val normalized = normalizeLocation(text)
            .replace("\\s+".toRegex(), "")
        val semantic = normalized.replace(Regex("[^\\u4e00-\\u9fa5A-Za-z0-9]"), "")
        if (normalized.length < 2) return false
        if (
            semantic in setOf("乘車單", "叫車單", "派車單", "預約單", "機場預約單", "市區單", "MW市區單", "叫車格式表") ||
            Regex("^(?:MW|MG|MD|MK|KK|YOYO)?(?:乘車單|叫車單|派車單|預約單|機場預約單|市區單|叫車格式表)$")
                .matches(semantic) ||
            semantic.endsWith("格式表")
        ) {
            return false
        }
        if (isHeaderOrPlaceholder(normalized)) return false
        if (isGenericDistrictOnly(normalized)) return false
        if (isRemarkTail(normalized)) return false
        if (isStandaloneTimeLine(normalized)) return false
        if (isReservationHeaderOnlyLine(text)) return false
        if (isDestinationCueLine(normalized)) return false
        if (normalized.contains("@")) return false
        if (normalized.contains("司機") || normalized.contains("駕駛") || normalized.contains("車型") ||
            normalized.contains("車款") || normalized.contains("車號") || normalized.contains("車牌") ||
            normalized.contains("車色") || normalized.contains("編號")
        ) {
            return false
        }
        if (chatBlacklist.any { normalized.startsWith(it) || normalized == it }) return false
        return Regex("[\\u4e00-\\u9fa5A-Za-z]").containsMatchIn(normalized)
    }

    private fun isRouteStopLine(line: String): Boolean {
        return Regex("^\\s*(?:中途|停靠點|停靠|暫停點)\\s*[：:]").containsMatchIn(line)
    }

    private fun isArrowRouteStopLine(line: String): Boolean {
        val trimmed = line.trimStart()
        return trimmed.startsWith("➜") || trimmed.startsWith("➡") || trimmed.startsWith("→")
    }

    private fun extractRouteStopRemarks(text: String): List<String> {
        val labels = listOf("中途", "停靠點", "停靠", "暫停點")
        return text.lines().mapNotNull { line ->
            val trimmed = line.trim()
            val label = labels.firstOrNull { trimmed.startsWith(it) } ?: return@mapNotNull null
            val value = trimmed.removePrefix(label).trim().trimStart('：', ':', ' ', '\t').trim()
            if (value.isBlank()) null else "$label $value"
        }
    }

    private fun extractEmbeddedRouteStopRemarks(text: String, pickup: String): List<String> {
        val pickupTagIndex = text.indexOf("[P_TAG]")
        val destinationTagIndex = text.indexOf("[D_TAG]")
        if (pickupTagIndex < 0 || destinationTagIndex <= pickupTagIndex) return emptyList()

        var between = normalizeLocation(text.substring(pickupTagIndex + "[P_TAG]".length, destinationTagIndex))
        val normalizedPickup = normalizeLocation(pickup)
        if (normalizedPickup.isNotBlank()) {
            between = between.replace(normalizedPickup, "").trim()
        }
        between = between.replace(Regex("^[（(][^）)]*[）)]"), "").trim()
        between = between.trim('：', ':', ',', '，', '、', ' ')
        if (between.isBlank() || !hasSpecificStreetAddressShape(between)) return emptyList()
        return listOf("中途 $between")
    }

    private fun hasFleetPickupPrefix(line: String): Boolean {
        return Regex("^\\s*[GCMWKMＹＭA-Z]\\s+").containsMatchIn(line)
    }

    private fun isKnownShortPoiAlias(text: String): Boolean {
        val compact = normalizeLocation(text)
            .replace("\\s+".toRegex(), "")
            .uppercase()
        return compact in shortPoiAliases
    }

    private fun isLikelyPickupPoiName(text: String): Boolean {
        val normalized = normalizeLocation(text)
            .replace("\\s+".toRegex(), "")
        if (normalized.length < 3) return false
        if (isHeaderOrPlaceholder(normalized)) return false
        if (isGenericDistrictOnly(normalized)) return false
        if (chatBlacklist.any { normalized.startsWith(it) || normalized == it }) return false
        if (hasKnownLandmarkAlias(normalized)) return true

        val poiTokens = listOf(
            "羊肉爐", "餐廳", "飯店", "酒店", "夜店", "酒吧", "KTV", "火鍋", "燒肉",
            "小吃", "麵", "咖啡", "茶", "會館", "社區", "大樓", "公園", "醫院",
            "診所", "學校", "大學", "高中", "國中", "國小", "宮", "廟", "寺",
            "殿", "市場", "夜市", "百貨", "商場", "影城", "門市", "分店", "店"
        )
        return poiTokens.any { normalized.contains(it) }
    }

    private fun isRawFlowPickupEvidence(pickup: String, destination: String): Boolean {
        val normalizedPickup = normalizeLocation(pickup)
            .replace("\\s+".toRegex(), "")
        val normalizedDestination = normalizeLocation(destination)
        if (normalizedPickup.length !in 2..12) return false
        if (!isSelectableDestinationLine(normalizedDestination)) return false
        if (isHeaderOrPlaceholder(normalizedPickup)) return false
        if (isGenericDistrictOnly(normalizedPickup)) return false
        if (chatBlacklist.any { normalizedPickup.startsWith(it) || normalizedPickup == it }) return false
        if (normalizedPickup.contains("@")) return false
        return Regex("[\\u4e00-\\u9fa5A-Za-z]").containsMatchIn(normalizedPickup)
    }

    private fun isAirportDropoffPickupCandidate(prefixPickup: String, destination: String): Boolean {
        if (!prefixPickup.contains("送機")) return false
        val normalizedDestination = normalizeLocation(destination)
        if (!normalizedDestination.contains("機場") && !normalizedDestination.contains("航廈")) return false
        return isLikelyAddress(prefixPickup)
    }

    private fun extractReservationPickupArrival(line: String, contextText: String): String? {
        val compactContext = contextText.replace("\\s+".toRegex(), "")
        val hasReservationRideCue =
            compactContext.contains("預約叫車") ||
                compactContext.contains("我要預約") ||
                compactContext.contains("叫車")
        if (!hasReservationRideCue) return null
        if (contextText.contains("[P_TAG]") || contextText.contains("[D_TAG]")) return null
        if (Regex("上車|下車|目地|目的地").containsMatchIn(contextText)) return null

        val match = Regex(
            "^\\s*(?:時間\\s*[：:]\\s*)?" +
                "(\\d{1,2}[:：]\\d{2}|\\b\\d{4}\\b|\\d{1,2}\\s*(?:點|\\.))" +
                "\\s*(?:到|抵達|到達)\\s*(.+)$"
        ).find(line) ?: return null
        val candidate = normalizeLocation(match.groupValues[2])
        if (candidate.isBlank()) return null
        if (isSelectableLocationLine(candidate) || isExplicitAddressLine(candidate)) return candidate
        return null
    }

    private fun isSelectableLocationLine(line: String): Boolean {
        return !isParentheticalRemarkLine(line) && isLikelyAddress(line)
    }

    private fun isSelectableDestinationLine(line: String): Boolean {
        if (isParentheticalRemarkLine(line)) return false
        val normalized = normalizeLocation(line)
        if (normalized.length <= 1) return false
        if (isHeaderOrPlaceholder(normalized)) return false
        if (chatBlacklist.any { normalized.startsWith(it) || normalized == it }) return false
        if (normalized.contains("司機") || normalized.contains("車型") || normalized.contains("車號") || normalized.contains("車牌") || normalized.contains("車色")) return false
        if (isRemarkTail(normalized) && !isLikelyAddress(normalized)) return false
        return true
    }

    private fun isParentheticalRemarkLine(line: String): Boolean {
        val trimmed = line.trimStart()
        return trimmed.startsWith("（") || trimmed.startsWith("(")
    }

    private fun isDestinationCueLine(line: String): Boolean {
        val trimmed = line.trim()
        return trimmed.contains("[D_TAG]") ||
            Regex("^(?:到|要到|接到|前往|去下|搭到|坐到|乘到)\\s*\\S+").containsMatchIn(trimmed)
    }

    private fun isStandaloneTimeLine(line: String): Boolean {
        val compact = line.replace("\\s+".toRegex(), "")
        return Regex("^(現在|稍後)?(\\d{1,2}[:：]\\d{2}|\\d{4}|\\d{1,2}點|\\d{1,2}\\.)$").matches(compact)
    }

    private fun isReservationHeaderOnlyLine(line: String): Boolean {
        val compact = line
            .replace("\\s+".toRegex(), "")
            .trim('(', ')', '（', '）')
        if (compact in setOf("尚未到轉發時間", "未到轉發時間")) return true
        return Regex(
            "^(?:⏰)?(?:預約|叫車時間|時間)?(?:\\d{1,2}/\\d{1,2})?(?:\\d{1,2}[:：]\\d{2}|\\d{4})(?:尚未到轉發時間)?$"
        ).matches(compact)
    }

    private fun isGenericDistrictOnly(text: String): Boolean {
        val originalCompact = normalizeLocation(text)
            .replace("\\s+".toRegex(), "")
        val compact = originalCompact
            .removeSuffix("區")
        if (Regex("^(?:台北|臺北|新北|桃園|基隆)?市?[\\u4e00-\\u9fa5]{1,4}(區|鄉|鎮|市)$").matches(originalCompact)) {
            return true
        }
        return compact in setOf(
            "板橋", "新店", "新莊", "三重", "蘆洲", "五股", "泰山", "淡水", "汐止", "林口",
            "土城", "萬華", "中山", "大同", "大安", "信義", "南港", "北投", "桃園",
            "樹林", "鶯歌", "永和", "中和", "內湖", "松山", "文山", "士林",
            "中壢", "台北", "臺北", "新北", "基隆"
        )
    }

    private fun isLikelyOrder(text: String): Boolean {
        if (nonOrderKeywords.any { text.contains(it) }) return false
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (lines.isNotEmpty() && lines.all { isHeaderOrPlaceholder(it) }) return false
        if (text.trimStart().startsWith("@")) return false
        if (chatKeywords.any { text.contains(it) }) return false
        if (isBareAddressContinuationFragment(text, lines)) return false
        val candidateScore = calculateCandidateScore(text)
        val hasLocation = hasStrongLocationEvidence(text)
        val hasDirective = hasOrderDirective(text)
        val formalOrderScaffold = hasFormalOrderScaffold(text)
        val fleetFallback = Regex("^[GCMWKMＹＭA-Z][\\s\\d]").containsMatchIn(text)
        val timedPickupRiskOrder = lines.any { isStandaloneTimeLine(it) } &&
            lines.any { isPotentialPickupLine(it) } &&
            lines.none { isDestinationCueLine(it) }
        return formalOrderScaffold ||
            (hasLocation && candidateScore >= 40) ||
            (hasDirective && candidateScore >= 55) ||
            fleetFallback ||
            timedPickupRiskOrder
    }

    private fun isBareAddressContinuationFragment(text: String, lines: List<String>): Boolean {
        if (lines.isEmpty() || lines.size > 3) return false
        if (hasOrderDirective(text) || hasFormalOrderScaffold(text) || flowRegex.containsMatchIn(text)) return false
        if (timeRegex.containsMatchIn(text)) return false
        if (Regex("^[GCMWKMＹＭA-Z][\\s\\d]").containsMatchIn(text)) return false
        if (Regex("^\\s*[^\\s:：]{1,16}\\s*[:：]").containsMatchIn(text)) return false

        val locationLines = lines.filter { isPotentialPickupLine(it) || isSelectableLocationLine(it) }
        if (locationLines.size != 1) return false

        val nonLocationLines = lines.filterNot { locationLines.contains(it) }
        return nonLocationLines.isNotEmpty() &&
            nonLocationLines.all { isContinuationOnlyRemarkLine(it) }
    }

    private fun isContinuationOnlyRemarkLine(line: String): Boolean {
        val compact = line.replace("\\s+".toRegex(), "")
        if (compact.isBlank()) return false
        val hasPassengerOrLuggage = Regex("(人|位|大|小|幼|兒|童|行李|件|箱|包|💼|🧳)", RegexOption.IGNORE_CASE)
            .containsMatchIn(compact)
        val onlyPassengerOrLuggageChars = Regex("^[\\d０-９一二三四五六七八九十兩人位大小幼兒童行李件箱包咖pP💼🧳/、,，+＋-]+$")
            .matches(compact)
        return hasPassengerOrLuggage && onlyPassengerOrLuggageChars
    }

    private fun calculateCandidateScore(text: String): Int {
        var score = 0
        if (text.contains("[P_TAG]")) score += 30
        if (text.contains("[D_TAG]")) score += 30
        if (flowRegex.containsMatchIn(text)) score += 35
        if (Regex("從\\s*\\S{2,32}?\\s*到\\s*\\S{2,32}").containsMatchIn(text)) score += 25
        if (Regex("(路|街|大道).{0,16}(段|巷|弄|號)").containsMatchIn(text)) score += 30
        if (Regex("(市|縣).{0,8}(區|鄉|鎮|市).{0,18}(路|街|大道|段|巷|弄|號)").containsMatchIn(text)) score += 25
        if (hasStrongLocationEvidence(text)) score += 15
        score += strongLocationKeywords.count { text.contains(it) }.coerceAtMost(4) * 5
        if (timeRegex.containsMatchIn(text)) score += 5
        if (hasOrderDirective(text)) score += 10

        val firstLines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }.take(3).joinToString("\n")
        if (hasStrongLocationEvidence(firstLines)) score += 10
        if (Regex("(?m)^\\s*(?:司機|駕駛|車型|車色|車號|車牌|電話|禁菸|禁煙)\\s*[：:]").containsMatchIn(text)) score -= 50
        if (Regex("回\\d+%|月費|勿擅自未收款|徵司機|先收車資|群規").containsMatchIn(text)) score -= 30
        if (Regex("^\\s*(?:\\[P_TAG\\]|上車)[：:●\\s]*.{0,2}\\s*$").containsMatchIn(text)) score -= 40
        if (Regex("請準時上車|準時上車").containsMatchIn(text) && !hasStrongLocationEvidence(text)) score -= 40
        return score
    }

    private fun hasOrderDirective(text: String): Boolean {
        return text.contains("[P_TAG]") ||
            text.contains("[D_TAG]") ||
            text.contains("上車") ||
            text.contains("下車") ||
            text.contains("目地") ||
            text.contains("目的") ||
            text.contains("叫車") ||
            text.contains("接機") ||
            text.contains("送機") ||
            text.contains("⬆") ||
            text.contains("⬇") ||
            flowRegex.containsMatchIn(text)
    }

    private fun hasFormalOrderScaffold(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        return compact.contains("市區單") &&
            (compact.contains("時間") || compact.contains("[P_TAG]") || compact.contains("[D_TAG]"))
    }

    private fun hasStrongLocationEvidence(text: String): Boolean {
        val normalized = normalizeAirportTerminalAliases(text)
        return Regex("(路|街|大道).{0,16}(段|巷|弄|號)").containsMatchIn(normalized) ||
            Regex("(市|縣).{0,8}(區|鄉|鎮|市).{0,18}(路|街|大道|段|巷|弄|號)").containsMatchIn(normalized) ||
            strongLocationKeywords.any { normalized.contains(it) }
    }

    private fun isLikelyAddress(text: String): Boolean {
        val t = normalizeLocation(text)
        if (t.length <= 1) return false
        if (extractDestinationCueValue(t).isNotBlank()) return false
        if (isHeaderOrPlaceholder(t)) return false
        if (chatBlacklist.any { t.startsWith(it) || t == it }) return false
        if (t.contains("司機") || t.contains("車型") || t.contains("車號") || t.contains("車牌") || t.contains("車色")) return false
        return hasKnownLandmarkAlias(t) || addressKeywords.any { t.contains(it) }
    }

    private fun hasKnownLandmarkAlias(normalizedText: String): Boolean {
        val compact = normalizedText.replace("\\s+".toRegex(), "").uppercase()
        return knownLandmarkAliases.any { compact.contains(it) } || hasTamsuiJunjueAlias(normalizedText)
    }

    private fun resolveKnownLandmarkNavigationTarget(
        normPickup: String,
        lines: List<String>,
        usedLineIndices: Set<Int>
    ): String {
        if (!hasTamsuiJunjueAlias(normPickup)) return ""
        return findExplicitAddressAfterTamsuiJunjueAlias(lines, usedLineIndices)
            ?: TAMSUI_JUNJUE_NAVIGATION_TARGET
    }

    private fun hasTamsuiJunjueAlias(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "").uppercase()
        return tamsuiJunjueAliases.any { compact.contains(it.replace("\\s+".toRegex(), "").uppercase()) }
    }

    private fun findExplicitAddressAfterTamsuiJunjueAlias(lines: List<String>, usedLineIndices: Set<Int>): String? {
        lines.forEachIndexed { index, line ->
            if (!hasTamsuiJunjueAlias(line)) return@forEachIndexed
            val nextIndex = index + 1
            if (usedLineIndices.contains(nextIndex)) return@forEachIndexed
            val next = lines.getOrNull(nextIndex)
                ?: return@forEachIndexed
            val normalized = normalizeLocation(next)
            if (normalized.isNotBlank() &&
                !hasTamsuiJunjueAlias(normalized) &&
                (isLikelyAddress(normalized) || isExplicitAddressLine(normalized))
            ) {
                return normalized
            }
        }
        return null
    }

    private fun isExplicitAddressLine(text: String): Boolean {
        return Regex("[\\u4e00-\\u9fa5]{1,12}(?:路|街|大道|巷|弄|號|号|之)\\s*\\d|\\d+\\s*(?:號|号|之|-)")
            .containsMatchIn(text)
    }

    private fun isHeaderOrPlaceholder(text: String): Boolean {
        val compact = text.replace("\\s+".toRegex(), "")
        if (compact.isBlank()) return true
        if (compact in setOf("上車", "下車", "現在", "時間現在", "市區單", "MW市區單", "MG&MD", "𝓜𝓖&𝓜𝓓")) return true
        if (compact.contains("預約") && !compact.any { it.isDigit() }) return true
        if (compact.contains("到皆標")) return true
        if (compact.contains("市區單") && !compact.any { it.isDigit() }) return true
        if (compact.contains("市區叫車") && !compact.any { it.isDigit() }) return true
        if (compact.startsWith("時間") || compact.startsWith("日期") || compact.startsWith("備註") || compact.startsWith("備注")) return true
        return false
    }

    private fun normalizeLocation(raw: String): String {
        var text = raw.trim()
        text = stripLeadingSpeakerPrefix(text)
        text = normalizeAirportTerminalAliases(text)
        text = text.replace(Regex("^\\d+[.。．、]\\s*"), "").trim()
        text = text.replace(Regex("^(?:⬆️|⬇️|⬆|⬇|📍|🚩|\\[P_TAG\\]|\\[D_TAG\\]|[●：:!！])+"), "").trim()
        text = text.replace(
            Regex("^[A-ZＧＣＭＷＫＹＭgcmwkmy]\\s*(?:\\d{4}|\\d{1,2}[:：]\\d{2})\\s*(?=\\S)"),
            ""
        ).trim()
        text = text.replace(Regex("^[A-ZＧＣＭＷＫＹＭgcmwkmy]\\s+(?=\\S)"), "").trim()
        text = text.replace(Regex("^[GYKＹgyk](?=[\\u4e00-\\u9fa5])"), "").trim()
        text = text.replace(Regex("^[MＭ](?=[\\u4e00-\\u9fa5]{1,8}(?:市|縣|區|鄉|鎮|路|街|大道|段|巷|弄|號))"), "").trim()
        text = text.replace(Regex("^Ｍ(?=醒吾科大)"), "").trim()
        text = text.replace(Regex("^\\d{1,2}[:：]\\d{2}\\s*(?=\\D)"), "").trim()
        text = text.replace(Regex("^\\d{4}\\s*(?=[\\u4e00-\\u9fa5])"), "").trim()
        text = text.replace(Regex("(#上車點|#上車|#下車點|#下車)$"), "").trim()
        text = text.replace(Regex("(上車|下車)$"), "").trim()
        text = text.replace(Regex("^我(?:要)?叫車[，,。\\.\\s]*"), "").trim()
        text = text.replace(Regex("^叫車[：:\\s]*"), "").trim()
        text = text.replace(Regex("^我要叫車[，,\\s]*"), "").trim()
        text = text.replace(Regex("^(?:我我在|我人在|我在|人在)\\s*"), "").trim()
        text = text.replace(Regex("^我要一台車\\s*"), "").trim()
        text = text.replace(Regex("^現在需要一台車\\s*"), "").trim()
        text = text.replace(Regex("^(?:接機|送機)[：:\\s]*"), "").trim()
        text = text.replace(Regex("^從\\s*"), "").trim()
        text = text.replace(Regex("^現在在"), "").trim()
        text = text.trim('，', ',', '。', '、', '：', ':', ' ')
        val maps = mapOf(
            "桃機" to "桃園機場",
            "松機" to "松山機場",
            "目地的" to "目的地",
            "墓的地" to "目的地"
        )
        maps.forEach { (k, v) -> if (text.contains(k)) text = text.replace(k, v) }
        return text
    }

    private fun normalizeAirportTerminalAliases(raw: String): String {
        var text = raw.trim()
            .replace('Ｔ', 'T')
            .replace('ｔ', 't')
            .replace('１', '1')
            .replace('２', '2')

        val compact = text.replace("\\s+".toRegex(), "")
        if (Regex("^(?:第一航廈|第1航廈|一航廈|一航|一行|T1)$", RegexOption.IGNORE_CASE).matches(compact)) {
            return "桃園機場第一航廈"
        }
        if (Regex("^(?:第二航廈|第2航廈|二航廈|二航|二行|T2)$", RegexOption.IGNORE_CASE).matches(compact)) {
            return "桃園機場第二航廈"
        }

        text = text.replace(
            Regex("(?:桃園機場|桃機|桃園|桃)\\s*(?:T\\s*1|第一航廈|第1航廈|一航廈|一航|一行)", RegexOption.IGNORE_CASE),
            "桃園機場第一航廈"
        )
        text = text.replace(
            Regex("(?:桃園機場|桃機|桃園|桃)\\s*(?:T\\s*2|第二航廈|第2航廈|二航廈|二航|二行)", RegexOption.IGNORE_CASE),
            "桃園機場第二航廈"
        )
        return text
    }

    private fun stripLeadingSpeakerPrefix(raw: String): String {
        val match = Regex("^([^\\n：:]{1,24})\\s*[：:]\\s*(\\S.*)$").find(raw) ?: return raw
        val prefix = match.groupValues[1].trim()
        val body = match.groupValues[2].trim()
        val reservedLabels = setOf("上車", "下車", "這裡上車", "這裡下車", "目地", "目的", "目的地", "時間", "日期", "備註", "備注", "叫車", "我要叫車")
        if (prefix in reservedLabels) return raw
        if (isLikelySpeakerName(prefix)) return body
        return raw
    }

    private fun isLikelySpeakerName(text: String): Boolean {
        if (text.isBlank()) return false
        if (addressKeywords.any { text.contains(it) }) return false
        if (text.any { it.isDigit() }) return false
        return Regex("^[\\p{L}\\p{M}\\p{N}_ .()（）\\-]{1,24}$").matches(text)
    }

    private fun splitDestinationRemark(destination: String): Pair<String, String> {
        val trimmed = destination.trim()
        val parts = trimmed.split(Regex("\\s+"), limit = 2)
        if (parts.size == 2 && isLikelyAddress(parts[0]) && isRemarkTail(parts[1])) {
            return parts[0] to parts[1]
        }
        return trimmed to ""
    }

    private fun normalizeRemarkForDisplay(text: String): String {
        return text.trim()
            .replace(Regex("(帶上樓\\s*\\d+)\\s*(?:匯款|轉帳|付款|收款)$"), "$1")
            .trim()
    }

    private fun isRemarkTail(text: String): Boolean {
        return text.contains("+") ||
            text.contains("休旅") ||
            text.contains("禁") ||
            text.equals("ASAP", ignoreCase = true) ||
            text.contains("代收") ||
            text.contains("此單") ||
            text.contains("回") ||
            text.contains("加") ||
            text.contains("轉帳") ||
            text.contains("匯款") ||
            text.contains("付款") ||
            text.contains("收款")
    }

    private fun calculateConfidence(pickup: String, destination: String, matchedRules: List<String>): Double {
        if (pickup.isBlank() || pickup == PARSING_PICKUP) return 0.0
        var score = 0.55
        if (matchedRules.any { it == "pickup_label" }) score += 0.25
        if (matchedRules.any { it == "flow_a_to_b" }) score += 0.2
        if (destination.isNotBlank()) score += 0.1
        if (isLikelyAddress(pickup)) score += 0.1
        return score.coerceAtMost(1.0)
    }
}
