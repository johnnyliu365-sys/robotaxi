package com.example.myapplication

import android.accessibilityservice.AccessibilityService
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Bundle
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import java.util.LinkedHashSet
import com.example.myapplication.EtaReplySendPolicy.HoldReason as EtaHold

class A2 : AccessibilityService() {

    private var lastJumpTime = 0L
    private var mentionRetryOrderId = ""
    private var mentionRetryCount = 0
    private var lastForegroundEvidenceAtMs = 0L
    private var lastForegroundScreenSignature = ""
    private val foregroundEvidenceSignatures = LinkedHashSet<String>()

    companion object {
        private const val LINE_PACKAGE_NAME = "jp.naver.line.android"
        private const val MIN_TASK_GAP_MS = 650L
        private val LINE_INPUT_RETRY_DELAY_MS = BuildConfig.LINE_INPUT_RETRY_DELAY_MS
        private val LINE_INPUT_RETRY_LIMIT = BuildConfig.LINE_INPUT_RETRY_LIMIT
        private const val LINE_BOTTOM_SCROLL_DELAY_MS = 90L
        private const val LINE_BOTTOM_SCROLL_RETRY_LIMIT = 8
        private const val LINE_STABLE_SCREEN_REQUIRED = 2
        private val MENTION_FALLBACK_SCAN_THRESHOLD = BuildConfig.MENTION_FALLBACK_SCAN_THRESHOLD
        private val MENTION_MENU_SCAN_LIMIT = BuildConfig.MENTION_MENU_SCAN_LIMIT
        private const val MAX_MENTION_ATTEMPTS = 2
        private val MENTION_RETRY_DELAY_MS = BuildConfig.MENTION_RETRY_DELAY_MS
        private val MENTION_SELECTED_SETTLE_MS = BuildConfig.MENTION_SELECTED_SETTLE_MS
        private const val ETA_REPLY_NODE_LIMIT: Int = 180
        private const val FOREGROUND_EVIDENCE_INTERVAL_MS = 1_200L
        private const val FOREGROUND_EVIDENCE_NODE_LIMIT = 260
        private const val FOREGROUND_EVIDENCE_TEXT_LIMIT = 90
        private const val FOREGROUND_EVIDENCE_EMIT_LIMIT = 10
        var isTaskPending = false
        var currentProcessingOrderId: String = ""
        var isProcessingTag = false 
        var lastJumpRequestedAtMs: Long = 0L
            set(value: Long) {
                field = value
                jumpGeneration++
            }
        private var jumpGeneration: Long = 0L
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        if (event.packageName?.toString() == LINE_PACKAGE_NAME) {
            maybeEmitForegroundEvidence(event)
            val now = System.currentTimeMillis()
            if (isTaskPending && (now - lastJumpTime > MIN_TASK_GAP_MS)) {
                isTaskPending = false 
                lastJumpTime = now
                val targetOrderId = currentProcessingOrderId
                
                if (isProcessingTag) {
                    finalizeTask(targetOrderId)
                    return
                }

                if (targetOrderId.isEmpty() || targetOrderId == OrderRepository.lastProcessedOrderId) return

                logLineEventDiagnostic(targetOrderId, event, now)
                OrderRepository.recordAutomationTiming(
                    targetOrderId,
                    WireLog.stage({ "line_event_accepted" }, WireLog.S_LINE_EVENT_ACCEPTED)
                )
                waitForLineInputAndExecute(targetOrderId, jumpGeneration)
            }
        }
    }

    private data class ForegroundTextItem(
        val text: String,
        val index: Int
    )

    private fun maybeEmitForegroundEvidence(event: AccessibilityEvent) {
        val now = System.currentTimeMillis()
        if (now - lastForegroundEvidenceAtMs < FOREGROUND_EVIDENCE_INTERVAL_MS) return
        val root = rootInActiveWindow ?: return
        if (root.packageName?.toString() != LINE_PACKAGE_NAME) return
        val texts = collectForegroundTexts(root)
        if (texts.isEmpty()) return
        val group = resolveForegroundGroup(texts.map { it.text })
        if (group.isBlank()) return

        val screenSignature = listOf(
            group,
            texts.takeLast(28).joinToString("|") { normalizeScreenText(it.text).take(80) }
        ).joinToString("|")
        if (screenSignature == lastForegroundScreenSignature) return
        lastForegroundScreenSignature = screenSignature
        lastForegroundEvidenceAtMs = now

        var emitted = 0
        for ((position, item) in texts.withIndex()) {
            if (emitted >= FOREGROUND_EVIDENCE_EMIT_LIMIT) break
            val text = item.text.trim()
            if (!isForegroundMessageCandidate(text)) continue
            val senderGuess = findForegroundSenderGuess(texts, position)
            val emittedThisItem = when {
                maybeEmitForegroundClaim(group, senderGuess, text, now, item.index) -> true
                maybeEmitForegroundDispatch(group, senderGuess, text, now, item.index) -> true
                maybeEmitForegroundOrder(group, senderGuess, text, now, item.index) -> true
                else -> false
            }
            if (emittedThisItem) emitted++
        }
    }

    private fun collectForegroundTexts(root: AccessibilityNodeInfo): List<ForegroundTextItem> {
        val result = mutableListOf<ForegroundTextItem>()
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var nodeCount = 0
        while (queue.isNotEmpty() && nodeCount < FOREGROUND_EVIDENCE_NODE_LIMIT) {
            val node = queue.removeFirst()
            nodeCount++
            val label = nodeLabel(node)
                .replace(Regex("\\s+"), " ")
                .trim()
            if (
                label.isNotBlank() &&
                label.length <= 260 &&
                !isForegroundUiChrome(label) &&
                result.none { it.text == label }
            ) {
                result += ForegroundTextItem(label, result.size)
                if (result.size >= FOREGROUND_EVIDENCE_TEXT_LIMIT) break
            }
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { queue.add(it) }
            }
        }
        return result
    }

    private fun resolveForegroundGroup(texts: List<String>): String {
        val activeGroup = OrderRepository.activeGroupName.trim()
        if (activeGroup.isNotBlank()) return activeGroup
        val screen = normalizeScreenText(texts.joinToString(" "))
        return OrderRepository.groupMappings
            .map { it.first.trim() }
            .firstOrNull { group ->
                val key = normalizeScreenText(group)
                key.length >= 2 && screen.contains(key)
            }
            .orEmpty()
    }

    private fun findForegroundSenderGuess(items: List<ForegroundTextItem>, position: Int): String {
        for (i in position - 1 downTo 0) {
            val candidate = items[i].text.trim()
            if (isLikelyForegroundSender(candidate)) return candidate
            if (isForegroundMessageCandidate(candidate)) break
        }
        return ""
    }

    private fun maybeEmitForegroundClaim(
        group: String,
        senderGuess: String,
        text: String,
        receivedAtMs: Long,
        visibleIndex: Int
    ): Boolean {
        if (senderGuess.isBlank()) return false
        val assessment = CompetitionReplyAuditPolicy.assessClaimReply(text)
        if (!assessment.isClaimLike) return false

        val candidates = OrderRepository.orders
            .filter { order ->
                order.groupName == group &&
                    receivedAtMs - order.timestamp in 0..CompetitionReplyAuditPolicy.CLAIM_EVIDENCE_WINDOW_MS
            }
            .map { order ->
                CompetitionReplyAuditPolicy.RecentOrderEvent(
                    orderId = order.id,
                    groupName = order.groupName,
                    pickup = order.roadName,
                    dropoff = order.destination,
                    receivedAt = order.timestamp,
                    ingestSequence = order.ingestSequence,
                    rawText = order.fullContent
                )
            }
            .sortedByDescending { it.receivedAt }
        val keywordCandidates = CompetitionReplyAuditPolicy.filterCandidatesByBidKeyword(
            candidates = candidates,
            bidKeyword = assessment.bidKeyword
        )
        val matchPool = if (keywordCandidates.isNotEmpty()) keywordCandidates else candidates
        val uniqueOrderIds = matchPool.map { it.orderId }.distinct()
        val matchedOrder = if (uniqueOrderIds.size == 1) matchPool.firstOrNull() else null
        val matchStatus = when {
            uniqueOrderIds.isEmpty() -> "NO_RECENT_ORDER"
            uniqueOrderIds.size == 1 && keywordCandidates.isNotEmpty() -> "UNIQUE_KEYWORD_ORDER"
            uniqueOrderIds.size == 1 -> "UNIQUE_RECENT_ORDER"
            else -> "MULTIPLE_RECENT_ORDERS"
        }
        return emitForegroundEvidence(
            signature = "claim|$group|$senderGuess|$text|$receivedAtMs",
            message = listOf(
                WireLog.cls(WireLog.C_FOREGROUND_CLAIM_REPLY),
                "group=${safeField(group, 120)}",
                "sender_guess=${safeField(senderGuess, 80)}",
                "dispatcher=${safeField(senderGuess, 80)}",
                "reply_sender=${safeField(senderGuess, 80)}",
                "reply_received_at_ms=$receivedAtMs",
                "visible_index=$visibleIndex",
                "match_status=$matchStatus",
                "n1=${candidates.map { it.orderId }.distinct().size}",
                "keyword_matched_order_count=${keywordCandidates.map { it.orderId }.distinct().size}",
                "matched_order_id=${safeField(matchedOrder?.orderId.orEmpty(), 120)}",
                "matched_pickup=${safeField(matchedOrder?.pickup.orEmpty(), 120)}",
                "matched_dropoff=${safeField(matchedOrder?.dropoff.orEmpty(), 120)}",
                "matched_order_received_at_ms=${matchedOrder?.receivedAt ?: 0L}",
                "bid_keyword=${safeField(assessment.bidKeyword.orEmpty(), 80)}",
                "bid_eta=${assessment.bidEtaMinutes ?: ""}",
                "reply_text=${safeField(text, 260)}",
                "source_quality=SOURCE_FOREGROUND_VISIBLE"
            ).joinToString("; ")
        )
    }

    private fun maybeEmitForegroundDispatch(
        group: String,
        senderGuess: String,
        text: String,
        receivedAtMs: Long,
        visibleIndex: Int
    ): Boolean {
        if (senderGuess.isBlank()) return false
        val trimmed = text.trim()
        if (!trimmed.startsWith("@") && !trimmed.startsWith("＠")) return false
        val userTag = OrderRepository.userTag.trim()
        val mentionsUserTag = NotificationMentionPolicy.isUserTagMention(trimmed, userTag)
        return emitForegroundEvidence(
            signature = "dispatch|$group|$senderGuess|$trimmed|$receivedAtMs",
            message = listOf(
                WireLog.cls(WireLog.C_FOREGROUND_DISPATCH_MENTION),
                "group=${safeField(group, 120)}",
                "sender_guess=${safeField(senderGuess, 80)}",
                "dispatcher=${safeField(senderGuess, 80)}",
                "notice_received_at_ms=$receivedAtMs",
                "visible_index=$visibleIndex",
                "user_tag=${safeField(userTag, 80)}",
                "mentions_user_tag=$mentionsUserTag",
                "notice_text=${safeField("$senderGuess : $trimmed", 360)}",
                "source_quality=SOURCE_FOREGROUND_VISIBLE"
            ).joinToString("; ")
        )
    }

    private fun maybeEmitForegroundOrder(
        group: String,
        senderGuess: String,
        text: String,
        receivedAtMs: Long,
        visibleIndex: Int
    ): Boolean {
        if (!isLikelyForegroundOrderText(text)) return false
        val parsed = OrderParser.parseNotificationMessage(text, group).firstOrNull { it.pickup.isNotBlank() }
            ?: return false
        val foregroundOrderId = "FG_${normalizeScreenText("$group|${parsed.pickup}|${parsed.destination}|$text").hashCode()}"
        return emitForegroundEvidence(
            signature = "order|$group|${parsed.pickup}|${parsed.destination}|$text",
            message = listOf(
                WireLog.cls(WireLog.C_FOREGROUND_ORDER),
                "order_id=$foregroundOrderId",
                "group=${safeField(group, 120)}",
                "sender_guess=${safeField(senderGuess, 80)}",
                "dispatcher=${safeField(senderGuess, 80)}",
                "received_at=$receivedAtMs",
                "visible_index=$visibleIndex",
                "source_quality=SOURCE_FOREGROUND_VISIBLE",
                "selected_raw=${safeField(text, 420)}",
                "pickup=${safeField(parsed.pickup, 160)}",
                "dropoff=${safeField(parsed.destination, 160)}",
                "remarks=${safeField(parsed.remarks, 180)}",
                "k1=${parsed.riskFlags.joinToString(",")}"
            ).joinToString("; ")
        )
    }

    private fun emitForegroundEvidence(signature: String, message: String): Boolean {
        val normalizedSignature = normalizeScreenText(signature).take(360)
        if (normalizedSignature.isBlank() || foregroundEvidenceSignatures.contains(normalizedSignature)) return false
        foregroundEvidenceSignatures.add(normalizedSignature)
        while (foregroundEvidenceSignatures.size > 240) {
            val iterator = foregroundEvidenceSignatures.iterator()
            if (iterator.hasNext()) {
                iterator.next()
                iterator.remove()
            } else {
                break
            }
        }
        OrderRepository.sendLogToServer(WireLog.FOREGROUND_MESSAGE, message)
        return true
    }

    private fun isLikelyForegroundSender(value: String): Boolean {
        val text = value.trim()
        if (text.isBlank() || text.length > 32) return false
        if (text.startsWith("@") || text.startsWith("＠")) return false
        if (isForegroundUiChrome(text)) return false
        if (isForegroundMessageCandidate(text)) return false
        if (Regex("^\\d{1,2}:\\d{2}$").matches(text)) return false
        return true
    }

    private fun isForegroundMessageCandidate(value: String): Boolean {
        val text = value.trim()
        if (text.isBlank()) return false
        if (text.length < 2) return false
        if (text.startsWith("@") || text.startsWith("＠")) return true
        if (CompetitionReplyAuditPolicy.assessClaimReply(text).isClaimLike) return true
        return isLikelyForegroundOrderText(text)
    }

    private fun isLikelyForegroundOrderText(value: String): Boolean {
        val text = value.trim()
        if (text.length < 4) return false
        if (isForegroundCarCard(text)) return false
        val orderCues = listOf(
            "上車", "下車", "目地", "目的", "[P_TAG]", "[D_TAG]",
            "⬆", "⬇", "到", "去", "機場", "航廈",
            "路", "街", "大道", "巷", "弄", "號"
        )
        return orderCues.count { text.contains(it, ignoreCase = true) } >= 2
    }

    private fun isForegroundCarCard(value: String): Boolean {
        val text = value.replace("\\s+".toRegex(), "")
        val cardCues = listOf("車款", "車型", "車牌", "車色", "編號", "駕駛", "共乘資訊")
        return cardCues.count { text.contains(it) } >= 2
    }

    private fun isForegroundUiChrome(value: String): Boolean {
        val text = value.trim()
        if (text in listOf("聊天", "好友", "主頁", "設定", "搜尋", "Search", "傳送", "Send")) return true
        if (text.startsWith("已讀")) return true
        if (Regex("^(上午|下午|凌晨|晚上)?\\s*\\d{1,2}:\\d{2}$").matches(text)) return true
        if (Regex("^\\d{1,3}/500\\+?$").matches(text)) return true
        return false
    }

    private fun waitForLineInputAndExecute(orderId: String, etaJump: Long, attempt: Int = 0): Unit {
        val root = rootInActiveWindow
        if (root != null && findEditText(root) != null) {
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ WireLog.dbg("line", "input", "found") }, WireLog.S_LINE_INPUT_FOUND), "attempt=$attempt")
            waitForLineBottomAndExecute(orderId, etaJump)
            return
        }

        if (attempt >= LINE_INPUT_RETRY_LIMIT) {
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "line_input_timeout" }, WireLog.S_LINE_INPUT_TIMEOUT), "attempt=$attempt")
            logLineJumpDiagnostic(orderId, root, attempt)
            executeStrictAutomation(root, orderId, etaJump)
            return
        }

        android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
            waitForLineInputAndExecute(orderId, etaJump, attempt + 1)
        }, LINE_INPUT_RETRY_DELAY_MS)
    }

    private fun waitForLineBottomAndExecute(orderId: String, etaJump: Long): Unit {
        val root = rootInActiveWindow
        if (root == null || findEditText(root) == null) {
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "line_bottom_force_failed" }, WireLog.S_LINE_BOTTOM_FORCE_FAILED), "missing_input=true")
            executeStrictAutomation(root, orderId, etaJump)
            return
        }

        val scrolled = scrollConversationToBottom(root)
        OrderRepository.recordAutomationTiming(
            orderId,
            WireLog.stage({ "line_bottom_forced" }, WireLog.S_LINE_BOTTOM_FORCED),
            "scrolled=$scrolled"
        )
        executeStrictAutomation(rootInActiveWindow ?: root, orderId, etaJump)
    }

    private fun logLineEventDiagnostic(orderId: String, event: AccessibilityEvent, now: Long) {
        val root = rootInActiveWindow
        val clickToLineEvent = if (lastJumpRequestedAtMs > 0L) now - lastJumpRequestedAtMs else -1L
        OrderRepository.sendLogToServer(
            WireLog.LINE_EVENT_DIAGNOSTIC,
            listOf(
                "order_id=${safeLog(orderId, 80)}",
                "event_type=${event.eventType}",
                "class=${safeLog(event.className?.toString().orEmpty(), 100)}",
                "has_root=${root != null}",
                "has_input=${root?.let { findEditText(it) } != null}",
                "click_to_line_event_ms=$clickToLineEvent",
                "group=${safeLog(OrderRepository.activeGroupName, 80)}"
            ).joinToString("; ")
        )
    }

    private fun logLineJumpDiagnostic(orderId: String, root: AccessibilityNodeInfo?, attempt: Int) {
        val currentRoot = root ?: rootInActiveWindow
        val snapshot = buildLineScreenSnapshot(currentRoot)
        OrderRepository.sendLogToServer(
            WireLog.LINE_JUMP_DIAGNOSTIC,
            listOf(
                "order_id=${safeLog(orderId, 80)}",
                "group=${safeLog(OrderRepository.activeGroupName, 80)}",
                "dispatcher=${safeLog(OrderRepository.activeDispatcher, 60)}",
                "attempt=$attempt",
                "has_root=${currentRoot != null}",
                "has_input=${snapshot.hasInput}",
                "target_group_seen=${snapshot.targetGroupSeen}",
                "line_home_like=${snapshot.lineHomeLike}",
                "search_like=${snapshot.searchLike}",
                "node_count=${snapshot.nodeCount}",
                "text_count=${snapshot.textCount}",
                "text_excerpt=${safeLog(snapshot.textExcerpt, 360)}"
            ).joinToString("; ")
        )
    }

    private data class LineScreenSnapshot(
        val hasInput: Boolean,
        val targetGroupSeen: Boolean,
        val lineHomeLike: Boolean,
        val searchLike: Boolean,
        val nodeCount: Int,
        val textCount: Int,
        val textExcerpt: String
    )

    private fun buildLineScreenSnapshot(root: AccessibilityNodeInfo?): LineScreenSnapshot {
        if (root == null) {
            return LineScreenSnapshot(
                hasInput = false,
                targetGroupSeen = false,
                lineHomeLike = false,
                searchLike = false,
                nodeCount = 0,
                textCount = 0,
                textExcerpt = ""
            )
        }

        val texts = mutableListOf<String>()
        var nodeCount = 0
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        while (queue.isNotEmpty() && nodeCount < 180) {
            val node = queue.removeFirst()
            nodeCount++
            val text = node.text?.toString()?.trim().orEmpty()
            val desc = node.contentDescription?.toString()?.trim().orEmpty()
            if (text.isNotBlank()) texts += text
            if (desc.isNotBlank()) texts += desc
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { queue.add(it) }
            }
        }

        val normalizedText = texts.joinToString(" ")
        val compactScreen = normalizeScreenText(normalizedText)
        val compactGroup = normalizeScreenText(OrderRepository.activeGroupName)
        val targetGroupSeen = compactGroup.length >= 2 &&
            (compactScreen.contains(compactGroup) || compactGroup.contains(compactScreen.take(compactGroup.length.coerceAtMost(24))))
        val lineHomeLike = listOf(
            "\u804a\u5929",
            "\u4e3b\u9801",
            "\u597d\u53cb",
            "VOOM",
            "\u9322\u5305",
            "\u8a2d\u5b9a"
        ).count { normalizedText.contains(it, ignoreCase = true) } >= 2
        val searchLike = listOf(
            "\u641c\u5c0b",
            "\u641c\u7d22",
            "Search"
        ).any { normalizedText.contains(it, ignoreCase = true) }

        return LineScreenSnapshot(
            hasInput = findEditText(root) != null,
            targetGroupSeen = targetGroupSeen,
            lineHomeLike = lineHomeLike,
            searchLike = searchLike,
            nodeCount = nodeCount,
            textCount = texts.size,
            textExcerpt = texts.distinct().take(24).joinToString(" | ")
        )
    }

    private fun normalizeScreenText(value: String): String {
        return value.replace(Regex("[^\\p{L}\\p{N}\\u4e00-\\u9fff]"), "").lowercase()
    }

    private fun buildScreenStabilitySignature(root: AccessibilityNodeInfo): String {
        val snapshot = buildLineScreenSnapshot(root)
        val compactExcerpt = normalizeScreenText(snapshot.textExcerpt).takeLast(260)
        return listOf(
            snapshot.hasInput,
            snapshot.nodeCount,
            snapshot.textCount,
            compactExcerpt
        ).joinToString("|")
    }

    private fun scrollConversationToBottom(root: AccessibilityNodeInfo): Boolean {
        val candidates = mutableListOf<AccessibilityNodeInfo>()
        var nodeCount = 0
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        while (queue.isNotEmpty() && nodeCount < 220) {
            val node = queue.removeFirst()
            nodeCount++
            val className = node.className?.toString().orEmpty()
            if (
                node.isScrollable &&
                !className.contains("EditText", ignoreCase = true) &&
                !className.contains("HorizontalScrollView", ignoreCase = true)
            ) {
                candidates += node
            }
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { queue.add(it) }
            }
        }
        for (candidate in candidates.asReversed()) {
            if (candidate.performAction(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD)) {
                return true
            }
        }
        return false
    }

    private fun executeStrictAutomation(root: AccessibilityNodeInfo?, orderId: String, etaJump: Long): Unit {
        if (!OrderRepository.isAutomaticSendingAllowed()) {
            OrderRepository.recordAutomationTiming(
                orderId,
                WireLog.stage({ "automation_blocked" }, WireLog.S_AUTOMATION_BLOCKED),
                WireLog.reason({ "automation_disabled" }, WireLog.R_AUTOMATION_DISABLED)
            )
            finalizeTask(orderId)
            return
        }
        val currentRoot = root ?: rootInActiveWindow ?: return
        if (currentRoot.packageName?.toString() != LINE_PACKAGE_NAME) {
            OrderRepository.recordAutomationTiming(
                orderId,
                WireLog.stage({ "automation_blocked" }, WireLog.S_AUTOMATION_BLOCKED),
                "${WireLog.reason({ "wrong_package_on_execute" }, WireLog.R_WRONG_PACKAGE_ON_EXECUTE)}=${currentRoot.packageName}"
            )
            OrderRepository.recordAttemptSendResult(
                orderId,
                WireLog.reason({ WireLog.dbg("prefill", "hold") }, WireLog.R_PREFILL_HOLD),
                WireLog.reason({ "wrong_package_on_execute" }, WireLog.R_WRONG_PACKAGE_ON_EXECUTE)
            )
            finalizeTask(orderId)
            return
        }
        val inputNode = findEditText(currentRoot) ?: return
        if (mentionRetryOrderId != orderId) {
            mentionRetryOrderId = orderId
            mentionRetryCount = 0
        }
        OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "automation_started" }, WireLog.S_AUTOMATION_STARTED))
        
        // Clear the input before automation to avoid leftover text.
        val argsClear = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "") }
        inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsClear)
        val afterClearText = inputNode.text?.toString().orEmpty()
        if (afterClearText.isNotBlank()) {
            sendInputStateDiagnostic(
                orderId = orderId,
                reason = "input_not_empty_after_clear",
                inputText = afterClearText
            )
            OrderRepository.activeHoldForReview = true
        }

        val dispatcher = OrderRepository.activeDispatcher
        val group = OrderRepository.activeGroupName
        val isMW = OrderRepository.isNoMentionGroup(group)
        val mentionOnly = OrderRepository.activeMentionOnly
        OrderRepository.activeMentionVerified = isMW

        if (!isMW) {
            inputNode.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
            
            // 輸入 @ 觸發 LINE 建議選單
            val argsAt = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "@") }
            inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsAt)
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_trigger_inserted" }, WireLog.S_MENTION_TRIGGER_INSERTED))

            var scanCount = 0
            var mentionMenuSeenLogged = false
            val handler = android.os.Handler(android.os.Looper.getMainLooper())
            
            val scanRunnable = object : Runnable {
                override fun run() {
                    val menuRoot = rootInActiveWindow ?: currentRoot
                    val hasMenu = hasSuggestionMenu(menuRoot)
                    if (hasMenu && !mentionMenuSeenLogged) {
                        mentionMenuSeenLogged = true
                        OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_menu_seen" }, WireLog.S_MENTION_MENU_SEEN), "scanCount=$scanCount")
                    }
                     
                    if (hasMenu || scanCount >= MENTION_FALLBACK_SCAN_THRESHOLD) {
                        val menuOption = findMentionOption(rootInActiveWindow ?: currentRoot, dispatcher, hasMenu)
                        if (menuOption != null) {
                            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ WireLog.dbg("mention", "candidate", "found") }, WireLog.S_MENTION_CANDIDATE_FOUND), "scanCount=$scanCount")
                            var clickable = menuOption
                            while (clickable != null && !clickable.isClickable) clickable = clickable.parent
                            val clicked = clickMentionOptionReplacingTrigger(inputNode, clickable)
                            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_candidate_clicked" }, WireLog.S_MENTION_CANDIDATE_CLICKED), "clicked=$clicked; scanCount=$scanCount")
                            if (!clicked) {
                                sendMentionTrace(
                                    reason = if (clickable == null) "mention_option_not_clickable" else "mention_option_click_failed",
                                    orderId = orderId,
                                    group = group,
                                    dispatcher = dispatcher,
                                    root = rootInActiveWindow ?: currentRoot,
                                    scanCount = scanCount,
                                    extra = "matched=${nodeLabel(menuOption)}"
                                )
                                fallbackMentionTextAndContinue(orderId, group, dispatcher, rootInActiveWindow ?: currentRoot, etaJump)
                                return
                            }
                            
                            handler.postDelayed({
                                val finalInput = findEditText(rootInActiveWindow ?: currentRoot)
                                val inputText = finalInput?.text?.toString().orEmpty()
                                if (inputText.trimStart().startsWith("@@")) {
                                    sendMentionTrace(
                                        reason = "mention_duplicate_at_after_selection",
                                        orderId = orderId,
                                        group = group,
                                        dispatcher = dispatcher,
                                        root = rootInActiveWindow ?: currentRoot,
                                        scanCount = scanCount,
                                        extra = "input=${safeLog(inputText, 80)}"
                                    )
                                    holdWithCurrentInput(orderId, group, dispatcher, rootInActiveWindow ?: currentRoot, "mention_duplicate_at", etaJump)
                                    return@postDelayed
                                }
                                if (!inputText.trimStart().startsWith("@") || inputText.trim() == "@") {
                                    sendMentionTrace(
                                        reason = "mention_selection_suspicious_before_payload",
                                        orderId = orderId,
                                        group = group,
                                        dispatcher = dispatcher,
                                        root = rootInActiveWindow ?: currentRoot,
                                        scanCount = scanCount,
                                        extra = "input=${safeLog(inputText, 80)}"
                                     )
                                     fallbackMentionTextAndContinue(orderId, group, dispatcher, rootInActiveWindow ?: currentRoot, etaJump)
                                     return@postDelayed
                                 }
                                  if (mentionOnly) {
                                      OrderRepository.activeMentionVerified = true
                                      OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_completed" }, WireLog.S_MENTION_COMPLETED), "mentionOnly=true; scanCount=$scanCount")
                                      OrderRepository.recordAttemptSendResult(orderId, "jump_only", "mention_only")
                                      finalizeTask(orderId)
                                      return@postDelayed
                                  }
                                  OrderRepository.activeMentionVerified = true
                                  OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_completed" }, WireLog.S_MENTION_COMPLETED), "scanCount=$scanCount")
                                  val roadPart = " ${OrderRepository.activeRoadName}"
                                  val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                                  cm.setPrimaryClip(ClipData.newPlainText("road", roadPart))
                                 finalInput?.performAction(AccessibilityNodeInfo.ACTION_PASTE)
                                OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "road_pasted" }, WireLog.S_ROAD_PASTED), "withMention=true")
                                waitForApiAndFinalize(orderId, group, etaJump)
                            }, MENTION_SELECTED_SETTLE_MS)
                        } else {
                            if (scanCount >= MENTION_MENU_SCAN_LIMIT) {
                                sendMentionTrace(
                                    reason = "mention_option_not_found_before_fallback",
                                    orderId = orderId,
                                    group = group,
                                    dispatcher = dispatcher,
                                    root = rootInActiveWindow ?: currentRoot,
                                    scanCount = scanCount
                                )
                                fallbackMentionTextAndContinue(orderId, group, dispatcher, rootInActiveWindow ?: currentRoot, etaJump)
                            } else {
                                if (scanCount == MENTION_FALLBACK_SCAN_THRESHOLD) {
                                    sendMentionTrace(
                                        reason = "mention_option_not_found_keep_waiting",
                                        orderId = orderId,
                                        group = group,
                                        dispatcher = dispatcher,
                                        root = rootInActiveWindow ?: currentRoot,
                                        scanCount = scanCount
                                    )
                                }
                                scanCount++
                                handler.postDelayed(this, 20)
                            }
                        }
                    } else {
                        scanCount++
                        handler.postDelayed(this, 20)
                    }
                }
            }
            handler.post(scanRunnable)
        } else {
            if (mentionOnly) {
                OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_skipped_mw" }, WireLog.S_MENTION_SKIPPED_NO_MENTION_GROUP), "mentionOnly=true")
                OrderRepository.recordAttemptSendResult(orderId, "jump_only", "mention_only")
                finalizeTask(orderId)
                return
            }
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "mention_skipped_mw" }, WireLog.S_MENTION_SKIPPED_NO_MENTION_GROUP))
            val roadPart = " ${OrderRepository.activeRoadName}"
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("road", roadPart))
            inputNode.performAction(AccessibilityNodeInfo.ACTION_PASTE)
            OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "road_pasted" }, WireLog.S_ROAD_PASTED), "withMention=false")
            waitForApiAndFinalize(orderId, group, etaJump)
        }
    }

    private fun clickMentionOptionReplacingTrigger(
        inputNode: AccessibilityNodeInfo?,
        clickable: AccessibilityNodeInfo?
    ): Boolean {
        if (clickable == null) return false
        val argsClear = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "")
        }
        inputNode?.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsClear)
        inputNode?.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        return clickable.performAction(AccessibilityNodeInfo.ACTION_CLICK)
    }

    private fun retryMentionAutomation(
        orderId: String,
        root: AccessibilityNodeInfo?,
        reason: String,
        etaJump: Long
    ): Boolean {
        if (mentionRetryOrderId != orderId) {
            mentionRetryOrderId = orderId
            mentionRetryCount = 0
        }
        if (mentionRetryCount >= MAX_MENTION_ATTEMPTS - 1) return false

        val currentRoot = root ?: rootInActiveWindow ?: return false
        val input = findEditText(currentRoot)
        val argsClear = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "")
        }
        input?.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsClear)
        OrderRepository.activeMentionVerified = false
        mentionRetryCount++
        OrderRepository.recordAutomationTiming(
            orderId,
            WireLog.stage({ "mention_retry_started" }, WireLog.S_MENTION_RETRY_STARTED),
            "retry=$mentionRetryCount; reason=$reason"
        )
        android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
            executeStrictAutomation(rootInActiveWindow ?: currentRoot, orderId, etaJump)
        }, MENTION_RETRY_DELAY_MS)
        return true
    }

    private fun fallbackMentionTextAndContinue(
        orderId: String,
        group: String,
        dispatcher: String,
        root: AccessibilityNodeInfo?,
        etaJump: Long
    ): Unit {
        val input = root?.let { findEditText(it) } ?: rootInActiveWindow?.let { findEditText(it) }
        if (retryMentionAutomation(orderId, root ?: rootInActiveWindow, "mention_auto_failed", etaJump)) {
            return
        }
        if (OrderRepository.activeMentionOnly) {
            val argsClear = Bundle().apply {
                putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "")
            }
            input?.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsClear)
            OrderRepository.recordAttemptSendResult(orderId, "jump_only", "mention_only")
            finalizeTask(orderId)
            return
        }
        OrderRepository.recordAutomationTiming(
            orderId,
            WireLog.stage({ "mention_retry_failed_hold" }, WireLog.S_MENTION_RETRY_FAILED_HOLD),
            "attempts=$MAX_MENTION_ATTEMPTS; reason=mention_auto_failed"
        )
        stopWithUnverifiedMention(orderId, group, dispatcher, root, "mention_auto_failed", etaJump)
    }

    private fun holdWithCurrentInput(
        orderId: String,
        group: String,
        dispatcher: String,
        root: AccessibilityNodeInfo?,
        reason: String,
        etaJump: Long
    ): Unit {
        sendMentionTrace(
            reason = "${reason}_hold_current_input",
            orderId = orderId,
            group = group,
            dispatcher = dispatcher,
            root = root ?: rootInActiveWindow,
            scanCount = 0
        )
        if (retryMentionAutomation(orderId, root ?: rootInActiveWindow, reason, etaJump)) {
            return
        }
        OrderRepository.recordAutomationTiming(
            orderId,
            WireLog.stage({ "mention_retry_failed_hold" }, WireLog.S_MENTION_RETRY_FAILED_HOLD),
            "attempts=$MAX_MENTION_ATTEMPTS; reason=$reason"
        )
        OrderRepository.activeHoldForReview = true
        OrderRepository.activeMentionVerified = false
        OrderRepository.recordAttemptSendResult(orderId, "mention_failed_hold", reason)
        finalizeTask(orderId)
    }

    private var etaReplyAttempt: EtaReplySendPolicy? = null

    private fun waitForApiAndFinalize(orderId: String, group: String, etaJump: Long): Unit {
        val identity: EtaReplySendPolicy.Identity = EtaReplySendPolicy.Identity(orderId, group, etaJump)
        if (!matchesEtaReplyIdentity(identity)) {
            logEtaReply(EtaHold.STALE_ATTEMPT)
            return
        }
        if (etaReplyAttempt?.identity == identity) return
        val attempt: EtaReplySendPolicy = EtaReplySendPolicy(identity)
        etaReplyAttempt = attempt
        if (OrderRepository.activeMentionOnly) {
            attempt.finish()
            OrderRepository.recordAttemptSendResult(orderId, "jump_only", "mention_only")
            finalizeTask(orderId)
            return
        }
        if (!OrderRepository.isAutomaticSendingAllowed()) {
            finishEtaReply(attempt, EtaHold.AUTOMATION_DISABLED)
            return
        }

        val startedAt: Long = android.os.SystemClock.elapsedRealtime()
        val handler: android.os.Handler = android.os.Handler(android.os.Looper.getMainLooper())
        OrderRepository.recordAutomationTiming(orderId, WireLog.stage({ "eta_wait_started" }, WireLog.S_ETA_WAIT_STARTED))
        val checkEta: Runnable = object : Runnable {
            override fun run(): Unit {
                if (!attempt.waitingForEta || !requireCurrentEtaReply(attempt)) return
                var eta: String? = OrderRepository.etaTextForOrder(orderId)
                if (eta == null && android.os.SystemClock.elapsedRealtime() - startedAt >= OrderRepository.ETA_DECISION_TIMEOUT_MS) {
                    OrderRepository.completeEtaFailure(orderId, "decision_timeout")
                    eta = OrderRepository.etaTextForOrder(orderId)
                    if (eta == null) {
                        finishEtaReply(attempt, EtaHold.ETA_UNAVAILABLE)
                        return
                    }
                }
                if (eta == null) scheduleEtaReply(attempt, handler, this, 50L)
                else prepareEtaReply(attempt, handler, eta)
            }
        }
        scheduleEtaReply(attempt, handler, checkEta)
    }

    private fun matchesEtaReplyIdentity(identity: EtaReplySendPolicy.Identity): Boolean =
        identity.orderId.isNotBlank() && identity.group.isNotBlank() && identity.jumpGeneration > 0L &&
            identity.jumpGeneration == jumpGeneration && identity.orderId == currentProcessingOrderId &&
            identity.group == OrderRepository.activeGroupName && !isTaskPending && !isProcessingTag &&
            identity.orderId != OrderRepository.lastProcessedOrderId

    private fun requireCurrentEtaReply(attempt: EtaReplySendPolicy): Boolean {
        if (etaReplyAttempt === attempt && matchesEtaReplyIdentity(attempt.identity)) return true
        if (attempt.finish()) logEtaReply(EtaHold.STALE_ATTEMPT)
        return false
    }

    private fun etaReplyAuthority(mentionRequired: Boolean): EtaHold? = when {
        !OrderRepository.isAutomaticSendingAllowed() || OrderRepository.activeMentionOnly -> EtaHold.AUTOMATION_DISABLED
        OrderRepository.isDebugMode -> EtaHold.DEBUG_MODE
        OrderRepository.activeHoldForReview -> EtaHold.REVIEW_REQUIRED
        mentionRequired && !OrderRepository.activeMentionVerified -> EtaHold.MENTION_UNVERIFIED
        else -> null
    }

    private fun prepareEtaReply(attempt: EtaReplySendPolicy, handler: android.os.Handler, eta: String): Unit {
        val mentionRequired: Boolean = !OrderRepository.isNoMentionGroup(attempt.identity.group)
        val initialAuthority: EtaHold? = etaReplyAuthority(mentionRequired)
        // Existing debug/risk holds allow preparing an exact draft for manual review only.
        if (initialAuthority != null && initialAuthority != EtaHold.DEBUG_MODE && initialAuthority != EtaHold.REVIEW_REQUIRED) {
            finishEtaReply(attempt, initialAuthority)
            return
        }
        val road: String = OrderRepository.activeRoadName
        val dispatcher: String = OrderRepository.activeDispatcher
        if (road.isBlank() || eta.isBlank()) {
            finishEtaReply(attempt, if (eta.isBlank()) EtaHold.ETA_UNAVAILABLE else EtaHold.DRAFT_MISMATCH)
            return
        }
        val expectedBefore: String = when {
            !mentionRequired -> " " + road
            OrderRepository.activeMentionVerified && dispatcher.isNotBlank() -> "@" + dispatcher + " " + road
            initialAuthority == EtaHold.REVIEW_REQUIRED -> road.trim() // Existing unverified-mention manual fallback.
            else -> {
                finishEtaReply(attempt, EtaHold.MENTION_UNVERIFIED)
                return
            }
        }
        val before: EtaComposer = readEtaComposer(attempt) ?: return
        if (before.draft != expectedBefore) {
            finishEtaReply(attempt, EtaHold.DRAFT_MISMATCH)
            return
        }
        val append: String = " " + eta
        val accepted: Boolean = try {
            val clipboard: ClipboardManager = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("eta", append))
            if (!requireCurrentEtaReply(attempt)) return
            if (!attempt.startPaste(android.os.SystemClock.elapsedRealtime())) return
            before.input.performAction(AccessibilityNodeInfo.ACTION_PASTE)
        } catch (_: RuntimeException) {
            finishEtaReply(attempt, EtaHold.PASTE_FAILED)
            return
        }
        if (!accepted) {
            finishEtaReply(attempt, EtaHold.PASTE_REJECTED)
            return
        }
        attempt.recordPasteAccepted(System.currentTimeMillis())
        if (initialAuthority != null) {
            finishEtaReply(attempt, initialAuthority)
            return
        }
        val draft: EtaReplyDraft = EtaReplyDraft(before.windowId, expectedBefore, expectedBefore + append, road, dispatcher, eta, mentionRequired)
        val checkDraft: Runnable = object : Runnable {
            override fun run(): Unit = sendEtaIfCurrent(attempt, draft, handler, this)
        }
        scheduleEtaReply(attempt, handler, checkDraft)
    }

    private data class EtaReplyDraft(
        val windowId: Int,
        val before: String,
        val expected: String,
        val road: String,
        val dispatcher: String,
        val eta: String,
        val mentionRequired: Boolean
    )

    private fun sendEtaIfCurrent(
        attempt: EtaReplySendPolicy,
        draft: EtaReplyDraft,
        handler: android.os.Handler,
        callback: Runnable
    ): Unit {
        if (!attempt.waitingForDraft || !requireCurrentEtaReply(attempt)) return
        val now: Long = android.os.SystemClock.elapsedRealtime()
        if (!attempt.mayStartClick(now)) {
            finishEtaReply(attempt, EtaHold.DEADLINE)
            return
        }
        val composer: EtaComposer = readEtaComposer(attempt) ?: return
        if (composer.windowId != draft.windowId) {
            finishEtaReply(attempt, EtaHold.WRONG_WINDOW)
            return
        }
        if (!requireCurrentEtaReply(attempt)) return
        val failure: EtaHold? = etaReplyAuthority(draft.mentionRequired)
        if (failure != null) {
            finishEtaReply(attempt, failure)
            return
        }
        if (OrderRepository.activeRoadName != draft.road ||
            OrderRepository.activeDispatcher != draft.dispatcher ||
            OrderRepository.etaTextForOrder(attempt.identity.orderId) != draft.eta ||
            OrderRepository.isNoMentionGroup(attempt.identity.group) == draft.mentionRequired
        ) {
            finishEtaReply(attempt, EtaHold.STALE_ATTEMPT)
            return
        }

        if (composer.draft != draft.expected) {
            if (composer.draft != draft.before) {
                finishEtaReply(attempt, EtaHold.DRAFT_MISMATCH)
                return
            }
            val remaining: Long = EtaReplySendPolicy.DEADLINE_MS - attempt.elapsed(android.os.SystemClock.elapsedRealtime())
            if (remaining <= 0L) finishEtaReply(attempt, EtaHold.DEADLINE)
            else scheduleEtaReply(attempt, handler, callback, minOf(remaining, EtaReplySendPolicy.DRAFT_POLL_MS))
            return
        }
        val button: AccessibilityNodeInfo = composer.send ?: run {
            finishEtaReply(attempt, EtaHold.SEND_UNAVAILABLE)
            return
        }
        if (!attempt.claimClick(android.os.SystemClock.elapsedRealtime())) {
            finishEtaReply(attempt, EtaHold.DEADLINE)
            return
        }
        val clicked: Boolean = try {
            button.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        } catch (_: RuntimeException) {
            attempt.recordClickReturn(System.currentTimeMillis(), false)
            finishEtaReply(attempt, EtaHold.CLICK_FAILED)
            return
        }
        val elapsed: Long = attempt.elapsed(android.os.SystemClock.elapsedRealtime())
        attempt.recordClickReturn(System.currentTimeMillis(), clicked)
        val outcome: EtaHold? = when {
            elapsed > EtaReplySendPolicy.DEADLINE_MS -> EtaHold.CLICK_OVERRUN
            !clicked -> EtaHold.CLICK_REJECTED
            else -> null
        }
        finishEtaReply(attempt, outcome, elapsed)
    }

    private fun scheduleEtaReply(
        attempt: EtaReplySendPolicy,
        handler: android.os.Handler,
        callback: Runnable,
        delay: Long = 0L
    ): Unit {
        val scheduled: Boolean = try {
            handler.postDelayed(callback, delay)
        } catch (_: RuntimeException) {
            false
        }
        if (!scheduled) finishEtaReply(attempt, EtaHold.SCHEDULE_FAILED)
    }

    private fun finishEtaReply(attempt: EtaReplySendPolicy, reason: EtaHold?, elapsed: Long? = null): Unit {
        if (!requireCurrentEtaReply(attempt) || !attempt.finish()) return
        val result: String = if (reason == null) "auto_reply_sent" else
            WireLog.reason({ WireLog.dbg("prefill", "hold") }, WireLog.R_PREFILL_HOLD)
        logEtaReply(reason, elapsed)
        emitEtaReplyEffects(attempt, reason)
        OrderRepository.recordAttemptSendResult(attempt.identity.orderId, result, reason?.code.orEmpty())
        finalizeTask(attempt.identity.orderId)
    }

    /** Preserve timing/report consumers, without doing logging work within the click budget. */
    private fun emitEtaReplyEffects(attempt: EtaReplySendPolicy, reason: EtaHold?): Unit {
        val orderId: String = attempt.identity.orderId
        val pasteAt: Long? = attempt.pasteAcceptedAtWallMs
        if (pasteAt != null) {
            OrderRepository.recordAutomationTiming(
                orderId, WireLog.stage({ "eta_pasted" }, WireLog.S_ETA_PASTED), occurredAt = pasteAt
            )
            OrderRepository.sendLogToServer(WireLog.ETA_REPLY_PREPARED, "prepared=true")
        }
        val click: EtaReplySendPolicy.ClickObservation? = attempt.clickObservation
        if (click != null) {
            val detail: String = "clicked=" + click.accepted
            OrderRepository.recordAutomationTiming(
                orderId, WireLog.stage({ "send_clicked" }, WireLog.S_SEND_CLICKED), detail, click.returnedAtWallMs
            )
            OrderRepository.sendLogToServer(WireLog.ETA_REPLY_SENT, detail)
        }
        if (reason != null) OrderRepository.sendLogToServer(WireLog.ETA_REPLY_HELD, "reason=" + reason.code)
    }

    private fun logEtaReply(reason: EtaHold?, elapsed: Long? = null): Unit {
        val code: String = reason?.code ?: "sent"
        Log.i("EtaReply", if (elapsed == null) code else code + " elapsed_ms=" + elapsed)
    }

    private data class EtaComposer(
        val windowId: Int,
        val input: AccessibilityNodeInfo,
        val draft: String,
        val send: AccessibilityNodeInfo?
    )

    private sealed interface EtaComposerRead {
        data class Ready(val composer: EtaComposer) : EtaComposerRead
        data class Unavailable(val reason: EtaHold) : EtaComposerRead
    }

    private fun readEtaComposer(attempt: EtaReplySendPolicy): EtaComposer? {
        val observation: EtaComposerRead = try {
            inspectEtaComposer(attempt.identity.group)
        } catch (_: RuntimeException) {
            EtaComposerRead.Unavailable(EtaHold.SNAPSHOT_FAILED)
        }
        return when (observation) {
            is EtaComposerRead.Ready -> observation.composer
            is EtaComposerRead.Unavailable -> {
                finishEtaReply(attempt, observation.reason)
                null
            }
        }
    }

    private fun inspectEtaComposer(group: String): EtaComposerRead {
        val root: AccessibilityNodeInfo = rootInActiveWindow ?: return EtaComposerRead.Unavailable(EtaHold.ROOT_UNAVAILABLE)
        if (root.packageName?.toString() != LINE_PACKAGE_NAME) return EtaComposerRead.Unavailable(EtaHold.WRONG_PACKAGE)
        val window: android.view.accessibility.AccessibilityWindowInfo =
            root.window ?: return EtaComposerRead.Unavailable(EtaHold.WRONG_WINDOW)
        val windowId: Int = root.windowId
        if (windowId < 0 || window.id != windowId || !window.isActive ||
            window.type != android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION ||
            group.equals("LINE", ignoreCase = true) || window.title?.toString() != group
        ) return EtaComposerRead.Unavailable(EtaHold.WRONG_WINDOW)

        val frame: android.graphics.Rect = android.graphics.Rect()
        window.getBoundsInScreen(frame)
        if (frame.isEmpty) return EtaComposerRead.Unavailable(EtaHold.WRONG_WINDOW)
        val headerBottom: Int = frame.top + frame.height() / 4
        val queue: ArrayDeque<AccessibilityNodeInfo> = ArrayDeque()
        val headings: MutableList<String?> = mutableListOf()
        val inputs: MutableList<AccessibilityNodeInfo> = mutableListOf()
        val buttons: MutableList<AccessibilityNodeInfo> = mutableListOf()
        queue.add(root)
        var visited: Int = 0
        while (queue.isNotEmpty()) {
            if (++visited > ETA_REPLY_NODE_LIMIT) return EtaComposerRead.Unavailable(EtaHold.SNAPSHOT_FAILED)
            val node: AccessibilityNodeInfo = queue.removeFirst()
            if (node.windowId != windowId || node.packageName?.toString() != LINE_PACKAGE_NAME ||
                !node.isVisibleToUser || node.isScrollable || node.collectionInfo != null
            ) continue
            val bounds: android.graphics.Rect = etaNodeBounds(node)
            if (!bounds.isEmpty && android.graphics.Rect.intersects(frame, bounds)) {
                val heading: Boolean = if (android.os.Build.VERSION.SDK_INT >= 28) node.isHeading
                    else node.collectionItemInfo?.isHeading == true
                if (heading && !node.isEditable && bounds.top >= frame.top && bounds.bottom <= headerBottom) {
                    val text: String? = node.text?.toString()?.takeIf { it.isNotBlank() }
                    val description: String? = node.contentDescription?.toString()?.takeIf { it.isNotBlank() }
                    headings.add(if (text != null && description != null && text != description) null else text ?: description)
                }
                if (node.isEditable && node.isEnabled && bounds.top >= headerBottom) inputs.add(node)
                if (node.isClickable && node.isEnabled && !node.isEditable && bounds.top >= headerBottom) {
                    val label: String? = node.text?.toString() ?: node.contentDescription?.toString()
                    if (label == "傳送" || label == "發送" || label == "Send") buttons.add(node)
                }
            }
            for (index: Int in 0 until node.childCount) node.getChild(index)?.let(queue::addLast)
        }
        if (headings.singleOrNull() != group) return EtaComposerRead.Unavailable(EtaHold.HEADER_UNVERIFIED)
        val input: AccessibilityNodeInfo = inputs.singleOrNull() ?: return EtaComposerRead.Unavailable(EtaHold.COMPOSER_UNAVAILABLE)
        val draft: String = input.text?.toString() ?: return EtaComposerRead.Unavailable(EtaHold.DRAFT_UNREADABLE)
        val inputBounds: android.graphics.Rect = etaNodeBounds(input)
        val send: AccessibilityNodeInfo? = buttons.singleOrNull { button ->
            val bounds: android.graphics.Rect = etaNodeBounds(button)
            bounds.left >= inputBounds.right && bounds.top < inputBounds.bottom && bounds.bottom > inputBounds.top
        }
        return EtaComposerRead.Ready(EtaComposer(windowId, input, draft, send))
    }

    private fun etaNodeBounds(node: AccessibilityNodeInfo): android.graphics.Rect {
        val bounds: android.graphics.Rect = android.graphics.Rect()
        node.getBoundsInScreen(bounds)
        return bounds
    }

    private fun stopWithUnverifiedMention(
        orderId: String,
        group: String,
        dispatcher: String,
        root: AccessibilityNodeInfo?,
        reason: String,
        etaJump: Long
    ): Unit {
        sendMentionTrace(
            reason = "${reason}_${WireLog.reason({ WireLog.dbg("manual", "payload", "hold") }, WireLog.R_MANUAL_PAYLOAD_HOLD)}",
            orderId = orderId,
            group = group,
            dispatcher = dispatcher,
            root = root ?: rootInActiveWindow,
            scanCount = 0
        )
        OrderRepository.activeHoldForReview = true
        OrderRepository.activeMentionVerified = false
        OrderRepository.recordAttemptSendResult(orderId, "mention_failed_hold", reason)
        val input = root?.let { findEditText(it) } ?: rootInActiveWindow?.let { findEditText(it) }
        val fallbackText = OrderRepository.activeRoadName.trim()
        val argsName = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, fallbackText)
        }
        input?.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, argsName)
        waitForApiAndFinalize(orderId, group, etaJump)
    }

    private fun hasSuggestionMenu(root: AccessibilityNodeInfo): Boolean {
        val nodes = root.findAccessibilityNodeInfosByViewId("jp.naver.line.android:id/suggestion_list")
        return nodes.isNotEmpty() || root.findAccessibilityNodeInfosByText("選擇標記對象").isNotEmpty()
    }

    private fun finalizeTask(orderId: String) {
        OrderRepository.lastProcessedOrderId = orderId
        OrderRepository.clearActive()
        if (mentionRetryOrderId == orderId) {
            mentionRetryOrderId = ""
            mentionRetryCount = 0
        }
        isProcessingTag = false
    }

    private fun findMentionOption(root: AccessibilityNodeInfo?, name: String, hasSuggestionMenu: Boolean): AccessibilityNodeInfo? {
        val safeRoot = root ?: return null
        if (!hasSuggestionMenu) {
            return findMentionOptionNearAllTab(safeRoot, name)
        }

        val queue = mutableListOf(safeRoot)
        while (queue.isNotEmpty()) {
            val n = queue.removeAt(0)
            if (n.text?.toString()?.contains(name) == true && n.className?.toString()?.contains("EditText") == false) return n
            for (i in 0 until n.childCount) n.getChild(i)?.let { queue.add(it) }
        }
        return null
    }

    private fun findMentionOptionNearAllTab(root: AccessibilityNodeInfo, name: String): AccessibilityNodeInfo? {
        val flatNodes = flattenAccessibilityNodes(root)
        val normalizedName = normalizeMentionCandidate(name)
        if (normalizedName.isBlank()) return null

        flatNodes.forEachIndexed { index, node ->
            if (nodeLabel(node) == "All") {
                val window = flatNodes
                    .drop(index + 1)
                    .take(120)

                findMentionOptionInCandidateWindow(window, name, normalizedName)?.let { return it }
            }
        }
        return null
    }

    private fun findMentionOptionInCandidateWindow(
        nodes: List<AccessibilityNodeInfo>,
        name: String,
        normalizedName: String
    ): AccessibilityNodeInfo? {
        nodes.forEachIndexed { index, node ->
            val label = nodeLabel(node)
            if (label.isBlank()) return@forEachIndexed

            val avatarName = label.removeSuffix("的個人圖片")
            if (label.endsWith("的個人圖片") && isMentionNameMatch(avatarName, name, normalizedName)) {
                nodes.drop(index + 1).take(4).firstOrNull {
                    isMentionNameMatch(nodeLabel(it), name, normalizedName)
                }?.let { return it }
                return node
            }
        }

        val textOnlyWindow = nodes.takeWhile { !nodeLabel(it).contains("以下為尚未閱讀") }
        return textOnlyWindow.firstOrNull { node ->
            val label = nodeLabel(node)
            val className = node.className?.toString().orEmpty()
            label.isNotBlank() &&
                !className.contains("EditText") &&
                isMentionNameMatch(label, name, normalizedName)
        }
    }

    private fun isMentionNameMatch(label: String, name: String, normalizedName: String): Boolean {
        val normalizedLabel = normalizeMentionCandidate(label)
        if (normalizedName.length <= 1) {
            return normalizedLabel == normalizedName
        }
        return label.contains(name, ignoreCase = true) ||
            normalizedLabel.contains(normalizedName, ignoreCase = true)
    }

    private fun normalizeMentionCandidate(value: String): String {
        return value.replace(Regex("[^\\p{L}\\p{N}]"), "")
    }

    private fun flattenAccessibilityNodes(root: AccessibilityNodeInfo): List<AccessibilityNodeInfo> {
        val result = mutableListOf<AccessibilityNodeInfo>()
        val queue = mutableListOf(root)
        while (queue.isNotEmpty()) {
            val node = queue.removeAt(0)
            result.add(node)
            for (i in 0 until node.childCount) node.getChild(i)?.let { queue.add(it) }
        }
        return result
    }

    private fun sendMentionTrace(
        reason: String,
        orderId: String,
        group: String,
        dispatcher: String,
        root: AccessibilityNodeInfo?,
        scanCount: Int,
        extra: String = ""
    ) {
        val safeRoot = root ?: rootInActiveWindow
        val suggestionCount = safeRoot
            ?.findAccessibilityNodeInfosByViewId("jp.naver.line.android:id/suggestion_list")
            ?.size ?: 0
        val inputText = safeRoot?.let { findEditText(it)?.text?.toString() }.orEmpty()
        val candidates = collectMentionCandidateTexts(safeRoot)
            .joinToString(" | ")
            .ifBlank { "(none)" }
        OrderRepository.sendLogToServer(
            WireLog.MENTION_TRACE,
            listOf(
                "reason=$reason",
                "orderId=$orderId",
                "group=${safeLog(group, 80)}",
                "dispatcher=${safeLog(dispatcher, 80)}",
                "scanCount=$scanCount",
                "hasMenu=${safeRoot?.let { hasSuggestionMenu(it) } == true}",
                "suggestionCount=$suggestionCount",
                "input=${safeLog(inputText, 80)}",
                "candidates=${safeLog(candidates, 700)}",
                "extra=${safeLog(extra, 160)}"
            ).joinToString("; ")
        )
        if (isMentionFailureReason(reason)) {
            OrderRepository.sendLogToServer(
                WireLog.MENTION_FAIL_DIAGNOSTIC,
                listOf(
                    "reason=$reason",
                    "order_id=${safeLog(orderId, 80)}",
                    "group=${safeLog(group, 80)}",
                    "dispatcher=${safeLog(dispatcher, 80)}",
                    "retry=$mentionRetryCount",
                    "scanCount=$scanCount",
                    "hasMenu=${safeRoot?.let { hasSuggestionMenu(it) } == true}",
                    "suggestionCount=$suggestionCount",
                    "input=${safeLog(inputText, 120)}",
                    "candidates=${safeLog(candidates, 360)}",
                    "extra=${safeLog(extra, 120)}"
                ).joinToString("; ")
            )
        }
    }

    private fun isMentionFailureReason(reason: String): Boolean {
        return reason.contains("click_fail", ignoreCase = true) ||
            reason.contains("not_clickable", ignoreCase = true) ||
            reason.contains("not_found_before_fallback", ignoreCase = true) ||
            reason.contains("duplicate", ignoreCase = true) ||
            reason.contains("suspicious", ignoreCase = true) ||
            reason.contains(WireLog.R_MANUAL_PAYLOAD_HOLD, ignoreCase = true) ||
            (BuildConfig.DEBUG && reason.contains(WireLog.dbg("manual", "payload", "hold"), ignoreCase = true)) ||
            reason.contains("hold_current_input", ignoreCase = true)
    }

    private fun sendInputStateDiagnostic(orderId: String, reason: String, inputText: String) {
        OrderRepository.sendLogToServer(
            WireLog.INPUT_STATE_DIAGNOSTIC,
            listOf(
                "reason=$reason",
                "order_id=${safeLog(orderId, 80)}",
                "group=${safeLog(OrderRepository.activeGroupName, 80)}",
                "dispatcher=${safeLog(OrderRepository.activeDispatcher, 80)}",
                "hold=${OrderRepository.activeHoldForReview}",
                "mention_verified=${OrderRepository.activeMentionVerified}",
                "input_length=${inputText.length}",
                "input=${safeLog(inputText, 180)}"
            ).joinToString("; ")
        )
    }

    private fun collectMentionCandidateTexts(root: AccessibilityNodeInfo?): List<String> {
        val safeRoot = root ?: return emptyList()
        val containers = safeRoot
            .findAccessibilityNodeInfosByViewId("jp.naver.line.android:id/suggestion_list")
            .takeIf { it.isNotEmpty() }
            ?: listOf(safeRoot)
        val result = linkedSetOf<String>()
        for (container in containers) {
            val queue = mutableListOf(container)
            while (queue.isNotEmpty() && result.size < 24) {
                val node = queue.removeAt(0)
                val label = nodeLabel(node)
                val className = node.className?.toString().orEmpty()
                if (label.isNotBlank() && !className.contains("EditText")) {
                    result.add(safeLog(label, 80))
                }
                for (i in 0 until node.childCount) node.getChild(i)?.let { queue.add(it) }
            }
        }
        return result.toList()
    }

    private fun nodeLabel(node: AccessibilityNodeInfo?): String {
        if (node == null) return ""
        return listOfNotNull(
            node.text?.toString(),
            node.contentDescription?.toString()
        ).joinToString(" ").trim()
    }

    private fun safeLog(value: String, limit: Int): String {
        return value
            .replace(Regex("\\s+"), " ")
            .trim()
            .take(limit)
    }

    private fun safeField(value: String, limit: Int): String {
        return safeLog(value, limit)
            .replace(";", "；")
            .replace("=", "＝")
    }

    private fun findEditText(root: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        val queue = mutableListOf(root)
        while (queue.isNotEmpty()) {
            val n = queue.removeAt(0)
            if (n.className?.toString()?.contains("EditText") == true) return n
            for (i in 0 until n.childCount) n.getChild(i)?.let { queue.add(it) }
        }
        return null
    }

    override fun onInterrupt() {}
}
