package com.example.myapplication

import android.app.Notification
import android.app.PendingIntent
import android.content.Context
import android.os.*
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.util.Log
import java.util.*
import java.util.concurrent.atomic.AtomicLong

class A1 : NotificationListenerService() {

    private val lastProcessedKeys = mutableSetOf<String>()
    private val semanticHistory = mutableMapOf<String, Long>()
    private val mainHandler = Handler(Looper.getMainLooper())
    private val workerThread = HandlerThread("OrderNotificationWorker").apply { start() }
    private val workerHandler = Handler(workerThread.looper)
    private val notificationTraffic = ArrayDeque<Long>()
    private val ingestSequenceCounter = AtomicLong(0L)
    private val recentOrderEvents = ArrayDeque<CompetitionReplyAuditPolicy.RecentOrderEvent>()
    private val pendingPeakSnapshots = mutableMapOf<String, MutableList<NotificationSnapshot>>()
    private val pendingPeakRunnables = mutableMapOf<String, Runnable>()
    private var sustainedPeakUntil: Long = 0L
    private val controlRefreshRunnable = object : Runnable {
        override fun run() {
            OrderRepository.refreshClientConfigIfStale()
            mainHandler.postDelayed(this, 30_000L)
        }
    }

    private data class TrafficSnapshot(
        val last10Seconds: Int,
        val last60Seconds: Int,
        val last5Minutes: Int,
        val isSustainedPeak: Boolean
    )

    private data class NotificationTextCandidate(
        val source: String,
        val text: String
    )

    private data class NotificationSnapshot(
        val ingestSequence: Long,
        val key: String,
        val candidates: List<NotificationTextCandidate>,
        val pendingIntent: PendingIntent?,
        val receivedAt: Long,
        val traffic: TrafficSnapshot,
        val evidence: NotificationEvidence,
        var formattedEvidenceDebug: String? = null
    )

    private data class ResolvedNotificationSnapshot(
        val source: NotificationSnapshot,
        val rawText: String,
        val groupName: String,
        val dispatcher: String
    )

    private data class ClaimReplyEvidenceCandidate(
        val source: String,
        val text: String,
        val assessment: CompetitionReplyAuditPolicy.ClaimReplyAssessment
    )

    private data class NotificationEvidence(
        val packageName: String,
        val category: String?,
        val title: String?,
        val text: String?,
        val bigText: String?,
        val subText: String?,
        val summaryText: String?,
        val textLines: List<String>,
        val messages: List<String>,
        val historicMessages: List<String>,
        val extrasRaw: Bundle?
    )

    override fun onCreate() {
        super.onCreate()
        OrderRepository.loadFromDisk(applicationContext)
        mainHandler.post(controlRefreshRunnable)
    }

    override fun onDestroy() {
        super.onDestroy()
        mainHandler.removeCallbacks(controlRefreshRunnable)
        workerThread.quitSafely()
    }

    private fun preNormalizeTags(input: String): String {
        var text = input
        val pTags = listOf("\u2B06\uFE0F車", "\u2B06\uFE0F", "\uD83D\uDCCD", "\uD83D\uDEA9", "#上車點", "這裡上車", "上車地點", "上車點", "⬆️車", "⬆️")
        val dTags = listOf("\u2B07\uFE0F車", "\u2B07\uFE0F", "目的地", "這裡下車", "下車地點", "下車點", "⬇️車", "⬇️", "目的", "目地", "客下")
        pTags.forEach { text = text.replace(it, "[P_TAG]") }
        dTags.forEach { text = text.replace(it, "[D_TAG]") }
        return text
    }

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        try {
            val packageName = sbn.packageName
            if (!packageName.contains("line", ignoreCase = true)) return

            OrderRepository.refreshClientConfigIfStale()
            val receivedAt = System.currentTimeMillis()
            val notificationCandidates = extractNotificationTextCandidates(sbn.notification)
            if (notificationCandidates.isEmpty()) return

            val traffic = recordNotificationTraffic(receivedAt)
            val evidence = buildNotificationEvidence(sbn)
            val snapshot = NotificationSnapshot(
                ingestSequence = ingestSequenceCounter.incrementAndGet(),
                key = sbn.key ?: "LINE_$receivedAt",
                candidates = notificationCandidates,
                pendingIntent = sbn.notification.contentIntent,
                receivedAt = receivedAt,
                traffic = traffic,
                evidence = evidence
            )

            workerHandler.post {
                if (isCaptureSetupComplete() && shouldDumpNotificationEvidence(snapshot.candidates)) {
                    logNotificationEvidence(notificationEvidenceDebug(snapshot))
                }
                routeSnapshot(snapshot)
            }
        } catch (e: Exception) {
            Log.e("SCAN_LOG", "解析異常: ${e.message}")
        }
    }

    private fun currentParserRules(): OrderParserRules {
        return OrderParserRules(
            dynamicNoiseRegex = OrderRepository.dynamicNoiseRegex,
            dynamicPickupTags = OrderRepository.dynamicPickupTags.toList(),
            dynamicDestTags = OrderRepository.dynamicDestTags.toList()
        )
    }

    private fun recordNotificationTraffic(now: Long): TrafficSnapshot {
        synchronized(notificationTraffic) {
            notificationTraffic.addLast(now)
            while (notificationTraffic.isNotEmpty() && now - notificationTraffic.first() > 300_000L) {
                notificationTraffic.removeFirst()
            }
            var last10Seconds = 0
            var last60Seconds = 0
            notificationTraffic.forEach { timestamp ->
                if (now - timestamp <= 10_000L) last10Seconds += 1
                if (now - timestamp <= 60_000L) last60Seconds += 1
            }
            if (notificationTraffic.size >= 100) {
                sustainedPeakUntil = now + 60_000L
            }
            return TrafficSnapshot(
                last10Seconds = last10Seconds,
                last60Seconds = last60Seconds,
                last5Minutes = notificationTraffic.size,
                isSustainedPeak = now <= sustainedPeakUntil
            )
        }
    }

    private fun routeSnapshot(snapshot: NotificationSnapshot) {
        val resolved = resolveSnapshot(snapshot) ?: return
        recordNotificationCandidate(resolved)
        if (!passesNotificationAdmission(resolved)) return

        if (shouldUsePeakPrecision(resolved)) {
            enqueuePeakSnapshot(snapshot)
        } else {
            processResolvedSnapshot(resolved)
        }
    }

    private fun isCaptureSetupComplete(): Boolean {
        return NotificationCapturePolicy.setupBlockReason(
            isClientIdentityReady = OrderRepository.isClientIdentityReady,
            hasAcceptedConsent = OrderRepository.hasAcceptedPilotConsent,
            monitoredGroups = OrderRepository.groupMappings.map { it.first },
            allowedDispatchers = OrderRepository.allowedDispatchers.toList()
        ) == null
    }

    private fun resolveSnapshot(snapshot: NotificationSnapshot): ResolvedNotificationSnapshot? {
        val rawText = selectNotificationText(snapshot.candidates)
        if (rawText.isBlank()) return null

        val title = candidateText(snapshot.candidates, "EXTRA_TITLE")
        val conversationTitle = candidateText(snapshot.candidates, "EXTRA_CONVERSATION_TITLE")
        val subText = candidateText(snapshot.candidates, "EXTRA_SUB_TEXT")
        val tickerText = candidateText(snapshot.candidates, "tickerText")
        val identity = NotificationIdentityResolver.resolve(
            title = title,
            conversationTitle = conversationTitle,
            subText = subText,
            tickerText = tickerText,
            monitoredGroups = OrderRepository.groupMappings.map { it.first }
        )

        return ResolvedNotificationSnapshot(
            source = snapshot,
            rawText = rawText,
            groupName = identity.groupName,
            dispatcher = identity.dispatcher
        )
    }

    private fun candidateText(candidates: List<NotificationTextCandidate>, source: String): String {
        return candidates.firstOrNull { it.source == source }?.text.orEmpty()
    }

    private fun shouldUsePeakPrecision(snapshot: ResolvedNotificationSnapshot): Boolean {
        val userTag = OrderRepository.userTag.trim()
        if (NotificationMentionPolicy.isUserTagMention(snapshot.rawText, userTag)) return false
        if (snapshot.source.traffic.isSustainedPeak) return true
        if (snapshot.source.traffic.last10Seconds >= 20) return true
        if (snapshot.source.traffic.last60Seconds >= 60) return true
        return looksIncompleteAtNotificationLevel(snapshot.rawText)
    }

    private fun looksIncompleteAtNotificationLevel(rawText: String): Boolean {
        val normalized = preNormalizeTags(rawText)
        val compact = normalized.replace("\\s+".toRegex(), "")
        if (compact.contains("...") || compact.contains("…")) return true
        val hasPickupCue = normalized.contains("[P_TAG]") || normalized.contains("上車")
        val hasDestinationCue = normalized.contains("[D_TAG]") ||
            normalized.contains("下車") ||
            normalized.contains("目地") ||
            normalized.contains("目的")
        return hasPickupCue && !hasDestinationCue
    }

    private fun enqueuePeakSnapshot(snapshot: NotificationSnapshot) {
        workerHandler.post {
            pendingPeakSnapshots.getOrPut(snapshot.key) { mutableListOf() }.add(snapshot)
            if (!pendingPeakRunnables.containsKey(snapshot.key)) {
                val runnable = Runnable {
                    val pending = pendingPeakSnapshots.remove(snapshot.key).orEmpty()
                    pendingPeakRunnables.remove(snapshot.key)
                    processPeakSnapshotBatch(snapshot.key, pending)
                }
                pendingPeakRunnables[snapshot.key] = runnable
                workerHandler.postDelayed(runnable, 280L)
            }
        }
    }

    private fun snapshotCompletenessScore(snapshot: NotificationSnapshot): Int {
        val rawText = selectNotificationText(snapshot.candidates)
        var score = notificationTextScore(rawText)
        if (rawText.contains("...") || rawText.contains("…")) score -= 120
        if (rawText.contains("\n")) score += 40
        return score
    }

    private fun notificationDecisionHint(snapshot: NotificationSnapshot): String {
        val rawText = selectNotificationText(snapshot.candidates)
        val normalized = preNormalizeTags(rawText)
        return listOf(
            if (looksIncompleteAtNotificationLevel(rawText)) "source_incomplete" else "source_complete",
            if (normalized.contains("[P_TAG]")) "has_pickup_cue" else "no_pickup_cue",
            if (normalized.contains("[D_TAG]")) "has_dropoff_cue" else "no_dropoff_cue",
            if (OrderParser.isCarCard(rawText)) "car_card" else "not_car_card"
        ).joinToString("|")
    }

    private fun logIngestUpdateTiming(notificationKey: String, uniqueSnapshots: List<NotificationSnapshot>) {
        if (uniqueSnapshots.size < 2) return
        val first = uniqueSnapshots.first()
        val firstRaw = selectNotificationText(first.candidates)
        val firstScore = snapshotCompletenessScore(first)
        val firstIncomplete = looksIncompleteAtNotificationLevel(firstRaw)
        val firstHint = notificationDecisionHint(first)

        uniqueSnapshots.drop(1).forEach { update ->
            val updateRaw = selectNotificationText(update.candidates)
            val updateScore = snapshotCompletenessScore(update)
            val updateIncomplete = looksIncompleteAtNotificationLevel(updateRaw)
            val recovered = firstIncomplete && !updateIncomplete && updateScore > firstScore
            val decisionChanged = notificationDecisionHint(update) != firstHint
            OrderRepository.sendLogToServer(
                WireLog.INGEST_UPDATE_TIMING,
                listOf(
                    "notification_key=${notificationKey.replace("\n", " ").take(160)}",
                    "first_ingest_sequence=${first.ingestSequence}",
                    "update_ingest_sequence=${update.ingestSequence}",
                    "delta_ms=${update.receivedAt - first.receivedAt}",
                    "first_completeness_score=$firstScore",
                    "update_completeness_score=$updateScore",
                    "recovered=$recovered",
                    "decision_changed=$decisionChanged"
                ).joinToString("; ")
            )
        }
    }

    private fun processPeakSnapshotBatch(notificationKey: String, snapshots: List<NotificationSnapshot>) {
        if (snapshots.isEmpty()) return
        val uniqueSnapshots = snapshots
            .groupBy { snapshotRawIdentity(it) }
            .values
            .mapNotNull { sameRaw -> sameRaw.maxByOrNull(::snapshotCompletenessScore) }
            .sortedBy { it.ingestSequence }

        if (uniqueSnapshots.size > 1) {
            logIngestUpdateTiming(notificationKey, uniqueSnapshots)
            val excerpts = uniqueSnapshots.joinToString(" || ") { snapshot ->
                "#${snapshot.ingestSequence}:${selectNotificationText(snapshot.candidates).replace("\n", " ").take(90)}"
            }
            OrderRepository.sendLogToServer(
                WireLog.DUPLICATE_CLASSIFICATION,
                "${WireLog.cls(WireLog.C_NOTIFICATION_UPDATE)}; key=$notificationKey; count=${uniqueSnapshots.size}; sequences=${uniqueSnapshots.joinToString(",") { it.ingestSequence.toString() }}; excerpts=$excerpts"
            )
        }

        uniqueSnapshots.forEach(::processSnapshot)
    }

    private fun snapshotRawIdentity(snapshot: NotificationSnapshot): String {
        return selectNotificationText(snapshot.candidates)
            .replace("\\s+".toRegex(), " ")
            .trim()
    }

    private fun processSnapshot(snapshot: NotificationSnapshot) {
        val resolved = resolveSnapshot(snapshot) ?: return
        recordNotificationCandidate(resolved)
        if (OrderParser.isCarCard(resolved.rawText)) return
        if (!passesNotificationAdmission(resolved)) return
        processResolvedSnapshot(resolved)
    }

    private fun recordNotificationCandidate(snapshot: ResolvedNotificationSnapshot) {
        if (OrderRepository.recordNotificationCandidate(
                groupName = snapshot.groupName,
                dispatcher = snapshot.dispatcher,
                includeDispatcher = shouldCollectDispatcherCandidate(snapshot)
            )
        ) {
            OrderRepository.saveSettings(this)
        }
    }

    private fun shouldCollectDispatcherCandidate(snapshot: ResolvedNotificationSnapshot): Boolean {
        if (snapshot.dispatcher.isBlank()) return false
        if (OrderParser.isCarCard(snapshot.rawText)) return false
        if (NotificationMentionPolicy.isUserTagMention(snapshot.rawText, OrderRepository.userTag.trim())) return false
        if (NotificationNoisePolicy.isMwCopiedOrderSuspectedTruncatedDriverReport(snapshot.rawText)) return false
        if (snapshot.rawText.trimStart().startsWith("@")) return false
        return OrderParser.parseNotificationMessage(
            snapshot.rawText,
            snapshot.groupName,
            currentParserRules()
        ).any { parsed ->
            parsed.isSuccess &&
                parsed.pickup.isNotBlank() &&
                (parsed.destination.isNotBlank() || parsed.orderTime.isNotBlank() || parsed.confidence >= 0.70)
        }
    }

    private fun passesNotificationAdmission(snapshot: ResolvedNotificationSnapshot): Boolean {
        val monitoredGroups = OrderRepository.groupMappings.map { it.first }
        val blockReason = NotificationCapturePolicy.setupBlockReason(
            isClientIdentityReady = OrderRepository.isClientIdentityReady,
            hasAcceptedConsent = OrderRepository.hasAcceptedPilotConsent,
            monitoredGroups = monitoredGroups,
            allowedDispatchers = OrderRepository.allowedDispatchers.toList()
        )
        if (blockReason != null) {
            Log.d("SCAN_LOG", "Notification ignored before setup completion: $blockReason")
            return false
        }

        if (monitoredGroups.none { configured ->
                NotificationIdentityResolver.matchesConfiguredGroup(snapshot.groupName, configured)
            }) {
            logDroppedNotification("group_not_monitored", snapshot)
            return false
        }
        return true
    }

    private fun processResolvedSnapshot(snapshot: ResolvedNotificationSnapshot) {
        try {
            if (OrderParser.isCarCard(snapshot.rawText)) return
            if (NotificationNoisePolicy.isPreAdmissionNoise(
                    rawText = snapshot.rawText,
                    groupName = snapshot.groupName,
                    dispatcher = snapshot.dispatcher,
                    monitoredGroups = OrderRepository.groupMappings.map { it.first }
                )
            ) {
                return
            }
            val userTag = OrderRepository.userTag.trim()
            val isTag = NotificationMentionPolicy.isUserTagMention(snapshot.rawText, userTag)

            if (!OrderRepository.isMonitoringActive) {
                logDroppedNotification("monitoring_inactive", snapshot)
                return
            }
            val allowedDispatchers = OrderRepository.allowedDispatchers
            val hasDispatcherWhitelist = allowedDispatchers.any { it.isNotBlank() }
            val isAllowedDispatcher = allowedDispatchers.any { matchesDispatcherAlias(snapshot.dispatcher, it) }

            if (isTag) {
                if (!isAllowedDispatcher) {
                    logDroppedNotification("tag_sender_not_allowed", snapshot)
                    return
                }
                val taggedMessage = NotificationMentionPolicy.extractUserTagMessage(snapshot.rawText, userTag)
                    ?: snapshot.rawText
                mainHandler.post {
                    OrderRepository.addTaggedMentionMessage(
                        context = applicationContext,
                        groupName = snapshot.groupName,
                        dispatcher = snapshot.dispatcher,
                        message = taggedMessage,
                        rawText = snapshot.rawText,
                        timestamp = snapshot.source.receivedAt
                    )
                }
                return
            }

            if (isAllowedDispatcher) {
                logDispatchMentionEvidenceIfNeeded(snapshot)
            } else {
                if (NotificationNoisePolicy.isMwCopiedOrderSuspectedTruncatedDriverReport(snapshot.rawText)) {
                    logSuppressedNotification("mw_copied_order_suspected_truncated_driver_report", snapshot)
                    return
                }
                val claimEvidenceLogged = logClaimReplyEvidenceIfNeeded(snapshot)
                if (logCompetitionReplyIfNeeded(snapshot)) return
                if (claimEvidenceLogged) return
                if (hasDispatcherWhitelist) {
                    logDroppedNotification("dispatcher_not_allowed", snapshot)
                    return
                }
            }
            resolveBackendNotificationAndSend(snapshot)
        } catch (e: Exception) {
            Log.e("SCAN_LOG", "快照解析異常: ${e.message}")
        }
    }

    private fun resolveBackendNotificationAndSend(snapshot: ResolvedNotificationSnapshot) {
        OrderRepository.resolveNotificationDecision(
            rawText = snapshot.rawText,
            groupName = snapshot.groupName,
            dispatcher = snapshot.dispatcher,
            receivedAt = snapshot.source.receivedAt,
            ingestSequence = snapshot.source.ingestSequence
        ) { result ->
            if (result?.status == "success") {
                val orders = result.orders.filter { it.isOrder }
                if (orders.isEmpty()) {
                    logDroppedNotification("backend_no_order", snapshot)
                    return@resolveNotificationDecision
                }
                orders.forEachIndexed { index, decision ->
                    sendParsedOrderToRepository(
                        pendingIntent = snapshot.source.pendingIntent,
                        group = snapshot.groupName,
                        disp = snapshot.dispatcher,
                        parsed = decision.toParsedOrder(snapshot.rawText, result.parserVersion, index),
                        isTag = false,
                        rawNotificationText = snapshot.rawText,
                        notificationSnapshot = snapshot.source,
                        receivedAt = snapshot.source.receivedAt
                    )
                }
                return@resolveNotificationDecision
            }
            sendLocalParserHoldFallback(snapshot, result?.errorMessage ?: "backend_resolve_unavailable")
        }
    }

    private fun BackendOrderDecision.toParsedOrder(
        rawText: String,
        parserVersion: String,
        index: Int
    ): ParsedOrder {
        val convertedRisks = riskFlags.mapNotNull { raw ->
            runCatching { OrderRiskFlag.valueOf(raw.trim()) }.getOrNull()
        }.toMutableList()
        if ((!canAutoReply || likelyTruncated) && OrderRiskFlag.R8 !in convertedRisks) {
            convertedRisks += OrderRiskFlag.R8
        }
        val reason = when {
            pickup.isBlank() -> C_P0
            failureReason.isNotBlank() && !canAutoReply -> failureReason
            else -> null
        }
        return ParsedOrder(
            sourceText = rawText,
            cleanedText = rawText,
            pickup = pickup,
            destination = dropoff,
            remarks = remarks,
            orderTime = orderTime,
            confidence = confidence,
            failureReason = reason,
            matchedRules = listOf(
                "backend_decision",
                parserVersion,
                "idx=$index",
                "type=$orderType",
                "time=$orderTimeType"
            ) + matchedRules,
            pickupConfidence = if (pickup.isNotBlank()) EvidenceConfidence.HIGH else EvidenceConfidence.NONE,
            dropoffConfidence = if (dropoff.isNotBlank()) EvidenceConfidence.HIGH else EvidenceConfidence.NONE,
            riskFlags = convertedRisks.distinct()
        )
    }

    private fun sendLocalParserHoldFallback(
        snapshot: ResolvedNotificationSnapshot,
        reason: String
    ) {
        val rules = currentParserRules()
        OrderParser.parseNotificationMessage(snapshot.rawText, snapshot.groupName, rules).forEach { parsed ->
            val risks = (parsed.riskFlags + OrderRiskFlag.R8).distinct()
            val held = ParsedOrder(
                sourceText = parsed.sourceText,
                cleanedText = parsed.cleanedText,
                pickup = parsed.pickup,
                destination = parsed.destination,
                remarks = parsed.remarks,
                orderTime = parsed.orderTime,
                confidence = parsed.confidence,
                failureReason = parsed.failureReason,
                matchedRules = parsed.matchedRules + "backend_fallback_hold:$reason",
                filteredLines = parsed.filteredLines,
                pickupLat = parsed.pickupLat,
                pickupLng = parsed.pickupLng,
                pickupNavigationTarget = parsed.pickupNavigationTarget,
                pickupConfidence = parsed.pickupConfidence,
                dropoffConfidence = parsed.dropoffConfidence,
                riskFlags = risks,
                dropoffCandidates = parsed.dropoffCandidates
            )
            sendParsedOrderToRepository(
                pendingIntent = snapshot.source.pendingIntent,
                group = snapshot.groupName,
                disp = snapshot.dispatcher,
                parsed = held,
                isTag = false,
                rawNotificationText = snapshot.rawText,
                notificationSnapshot = snapshot.source,
                receivedAt = snapshot.source.receivedAt
            )
        }
    }

    private fun logSuppressedNotification(reason: String, snapshot: ResolvedNotificationSnapshot) {
        val excerpt = snapshot.rawText.replace("\n", " ").take(240)
        OrderRepository.sendLogToServer(
            WireLog.NOTIF_SUPPRESSED,
            "reason=$reason; group=${snapshot.groupName}; dispatcher=${snapshot.dispatcher}; " +
                "traffic10=${snapshot.source.traffic.last10Seconds}; traffic60=${snapshot.source.traffic.last60Seconds}; " +
                "excerpt=$excerpt"
        )
    }

    private fun logDroppedNotification(reason: String, snapshot: ResolvedNotificationSnapshot) {
        if (!isLikelyOrder(snapshot.rawText)) return
        val excerpt = snapshot.rawText.replace("\n", " ").take(240)
        val message = "reason=$reason; group=${snapshot.groupName}; dispatcher=${snapshot.dispatcher}; " +
            "traffic10=${snapshot.source.traffic.last10Seconds}; traffic60=${snapshot.source.traffic.last60Seconds}; " +
            "excerpt=$excerpt\nfields:\n${notificationEvidenceDebug(snapshot.source).take(900)}"
        OrderRepository.sendLogToServer(WireLog.NOTIF_DROPPED, message)
    }

    private fun matchesDispatcherAlias(dispatcher: String, alias: String): Boolean {
        val cleanAlias = alias.trim()
        if (cleanAlias.isBlank()) return false
        if (dispatcher.contains(cleanAlias, ignoreCase = true)) return true

        val normalizedDispatcher = normalizeNameForMatch(dispatcher)
        val normalizedAlias = normalizeNameForMatch(cleanAlias)
        if (normalizedAlias.length >= 2) {
            return normalizedDispatcher.contains(normalizedAlias, ignoreCase = true)
        }
        return normalizedAlias.length == 1 &&
            (normalizedDispatcher == normalizedAlias || normalizedDispatcher.startsWith(normalizedAlias))
    }

    private fun normalizeNameForMatch(value: String): String {
        return value.replace(Regex("[^\\p{L}\\p{N}]"), "")
    }

    private fun extractNotificationTextCandidates(notification: Notification): List<NotificationTextCandidate> {
        val extras = notification.extras ?: return emptyList()
        val candidates = mutableListOf<NotificationTextCandidate>()
        fun addCandidate(source: String, value: CharSequence?) {
            val trimmed = value?.toString()?.trim().orEmpty()
            if (trimmed.isNotEmpty()) candidates.add(NotificationTextCandidate(source, trimmed))
        }

        addCandidate("EXTRA_TEXT", extras.getCharSequence(Notification.EXTRA_TEXT))
        addCandidate("EXTRA_BIG_TEXT", extras.getCharSequence(Notification.EXTRA_BIG_TEXT))
        addCandidate("EXTRA_TITLE", extras.getCharSequence(Notification.EXTRA_TITLE))
        addCandidate("EXTRA_TITLE_BIG", extras.getCharSequence(Notification.EXTRA_TITLE_BIG))
        addCandidate("EXTRA_CONVERSATION_TITLE", extras.getCharSequence(Notification.EXTRA_CONVERSATION_TITLE))
        addCandidate("EXTRA_SUB_TEXT", extras.getCharSequence(Notification.EXTRA_SUB_TEXT))
        addCandidate("EXTRA_SUMMARY_TEXT", extras.getCharSequence(Notification.EXTRA_SUMMARY_TEXT))
        addCandidate("EXTRA_INFO_TEXT", extras.getCharSequence(Notification.EXTRA_INFO_TEXT))
        addCandidate("tickerText", notification.tickerText)

        extras.getCharSequenceArray(Notification.EXTRA_TEXT_LINES)
            ?.joinToString("\n") { it.toString() }
            ?.let { addCandidate("EXTRA_TEXT_LINES", it) }

        addCandidate("EXTRA_MESSAGES", extractMessagingText(extras, Notification.EXTRA_MESSAGES))
        addCandidate("EXTRA_HISTORIC_MESSAGES", extractMessagingText(extras, Notification.EXTRA_HISTORIC_MESSAGES))

        return candidates.distinctBy { "${it.source}:${it.text}" }
    }

    private fun buildNotificationEvidence(sbn: StatusBarNotification): NotificationEvidence {
        val notification = sbn.notification
        val extras = notification.extras
        return NotificationEvidence(
            packageName = sbn.packageName,
            category = notification.category,
            title = extras?.getCharSequence(Notification.EXTRA_TITLE)?.toString(),
            text = extras?.getCharSequence(Notification.EXTRA_TEXT)?.toString(),
            bigText = extras?.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString(),
            subText = extras?.getCharSequence(Notification.EXTRA_SUB_TEXT)?.toString(),
            summaryText = extras?.getCharSequence(Notification.EXTRA_SUMMARY_TEXT)?.toString(),
            textLines = extras?.getCharSequenceArray(Notification.EXTRA_TEXT_LINES)
                ?.map { it.toString() }
                .orEmpty(),
            messages = extras?.let { extractMessagingTexts(it, Notification.EXTRA_MESSAGES) }.orEmpty(),
            historicMessages = extras?.let { extractMessagingTexts(it, Notification.EXTRA_HISTORIC_MESSAGES) }.orEmpty(),
            extrasRaw = extras
        )
    }

    private fun shouldDumpNotificationEvidence(candidates: List<NotificationTextCandidate>): Boolean {
        if (OrderRepository.isDebugMode) return true
        return looksIncompleteAtNotificationLevel(selectNotificationText(candidates))
    }

    private fun logNotificationEvidence(debugText: String) {
        debugText.chunked(3500).forEachIndexed { index, chunk ->
            Log.d("NOTI_DUMP", "part=${index + 1}\n$chunk")
        }
    }

    private fun selectNotificationText(candidates: List<NotificationTextCandidate>): String {
        return NotificationTextSelector.select(
            candidates.map { RankedNotificationTextCandidate(it.source, it.text) },
            ::notificationTextScore
        )
            ?.text
            .orEmpty()
    }

    private fun extractMessagingText(extras: Bundle, key: String): String {
        return extractMessagingTexts(extras, key).joinToString("\n")
    }

    private fun extractMessagingTexts(extras: Bundle, key: String): List<String> {
        val envelopes: Array<out Parcelable?> = extras.getParcelableArray(key) ?: return emptyList()
        return envelopes.mapNotNull { envelope: Parcelable? ->
            val message: Bundle = envelope as? Bundle ?: return@mapNotNull null
            if (!message.containsKey(MESSAGE_TEXT_KEY) || !message.containsKey(MESSAGE_TIME_KEY)) {
                return@mapNotNull null
            }
            val text: CharSequence = message.getCharSequence(MESSAGE_TEXT_KEY) ?: return@mapNotNull null
            text.toString().trim().takeIf { trimmed: String -> trimmed.isNotEmpty() }
        }
    }

    private fun notificationTextScore(text: String): Int {
        var score = text.length
        if (text.contains("上車") || text.contains("⬆") || text.contains("📍")) score += 200
        if (text.contains("下車") || text.contains("目地") || text.contains("目的") || text.contains("⬇")) score += 200
        if (text.contains("MW市區單") || text.contains("市區單")) score += 80
        if (text.contains("\n")) score += 80
        if (text.length <= 3) score -= 120
        return score
    }

    private fun formatNotificationCandidatesForDebug(candidates: List<NotificationTextCandidate>): String {
        return candidates
            .sortedWith(compareByDescending<NotificationTextCandidate> { notificationTextScore(it.text) }.thenByDescending { it.text.length })
            .joinToString("\n---\n") { candidate ->
                val preview = candidate.text.take(900)
                "${candidate.source} score=${notificationTextScore(candidate.text)} len=${candidate.text.length}\n$preview"
            }
            .ifBlank { "none" }
            .take(5000)
    }

    private fun formatNotificationEvidenceForDebug(
        evidence: NotificationEvidence,
        candidates: List<NotificationTextCandidate>
    ): String {
        val builder = StringBuilder()
        builder.appendLine("NotificationEvidence")
        builder.appendLine("packageName=${evidence.packageName}")
        builder.appendLine("category=${evidence.category.orEmpty()}")
        builder.appendLine("title=${evidence.title.orEmpty()}")
        builder.appendLine("text=${evidence.text.orEmpty()}")
        builder.appendLine("bigText=${evidence.bigText.orEmpty()}")
        builder.appendLine("subText=${evidence.subText.orEmpty()}")
        builder.appendLine("summaryText=${evidence.summaryText.orEmpty()}")
        builder.appendLine("textLines=${evidence.textLines.joinToString(" | ")}")
        builder.appendLine("messages=${evidence.messages.joinToString(" | ")}")
        builder.appendLine("historicMessages=${evidence.historicMessages.joinToString(" | ")}")
        builder.appendLine()
        builder.appendLine("Selected candidates:")
        builder.appendLine(formatNotificationCandidatesForDebug(candidates))
        builder.appendLine()
        builder.appendLine("Raw extras:")
        val extras = evidence.extrasRaw
        if (extras == null) {
            builder.appendLine("none")
        } else {
            extras.keySet().sorted().forEach { key ->
                builder.appendLine("$key -> ${bundleValueToDebugString(extras.get(key))}")
            }
        }
        return builder.toString().take(12000)
    }

    private fun notificationEvidenceDebug(snapshot: NotificationSnapshot): String {
        snapshot.formattedEvidenceDebug?.let { return it }
        return formatNotificationEvidenceForDebug(snapshot.evidence, snapshot.candidates).also {
            snapshot.formattedEvidenceDebug = it
        }
    }

    private fun bundleValueToDebugString(value: Any?): String {
        val rendered = when (value) {
            null -> "null"
            is CharSequence -> value.toString()
            is Bundle -> value.keySet().sorted().joinToString(prefix = "{", postfix = "}") { key ->
                "$key=${bundleValueToDebugString(value.get(key)).take(500)}"
            }
            is Array<*> -> value.joinToString(prefix = "[", postfix = "]") {
                bundleValueToDebugString(it).take(500)
            }
            is BooleanArray -> value.joinToString(prefix = "[", postfix = "]")
            is ByteArray -> "ByteArray(size=${value.size})"
            is CharArray -> value.joinToString(prefix = "[", postfix = "]")
            is DoubleArray -> value.joinToString(prefix = "[", postfix = "]")
            is FloatArray -> value.joinToString(prefix = "[", postfix = "]")
            is IntArray -> value.joinToString(prefix = "[", postfix = "]")
            is LongArray -> value.joinToString(prefix = "[", postfix = "]")
            is ShortArray -> value.joinToString(prefix = "[", postfix = "]")
            else -> value.toString()
        }
        return rendered
            .replace("\r", "\\r")
            .replace("\n", "\\n")
            .take(1600)
    }

    private fun sendParsedOrderToRepository(
        pendingIntent: PendingIntent?,
        group: String,
        disp: String,
        parsed: ParsedOrder,
        isTag: Boolean,
        rawNotificationText: String = parsed.sourceText,
        notificationSnapshot: NotificationSnapshot? = null,
        receivedAt: Long = System.currentTimeMillis()
    ) {
        val cleanedText = parsed.cleanedText
        if (cleanedText.isBlank()) return

        parsed.filteredLines.takeIf { it.isNotEmpty() && group.isNotEmpty() }?.let { lines ->
            val logMessage = "群組: $group\n已過濾行: ${lines.joinToString(" | ")}"
            OrderRepository.sendLogToServer(WireLog.FILTERED_NOISE, logMessage)
        }

        val normPickup = parsed.pickup
        val normDest = parsed.destination
        val normRemarks = parsed.remarks
        val orderTime = parsed.orderTime

        val contentHash = cleanedText.hashCode().toString()
        val uniqueId = if (isTag) "TAG_${group}_$contentHash" else "ORD_${group}_$contentHash"
        val likelyTruncated = !isTag && isLikelyTruncatedNotification(rawNotificationText, parsed)

        val shouldSkip = synchronized(this) {
            if (!isTag && parsed.isSuccess && !likelyTruncated) {
                val pKey = parsed.pickupNavigationTarget.ifBlank { normPickup }.take(24)
                val dKey = normDest.take(10)
                val semanticKey = "${group}_${pKey}_${dKey}"
                val now = System.currentTimeMillis()
                if (semanticHistory.containsKey(semanticKey)) {
                    val lastTime = semanticHistory[semanticKey] ?: 0L
                    if (now - lastTime < 60000) {
                        logDuplicateClassification(
                            classification = WireLog.C_PARTIAL_DUPLICATE,
                            uniqueId = uniqueId,
                            group = group,
                            disp = disp,
                            rawNotificationText = rawNotificationText,
                            notificationSnapshot = notificationSnapshot
                        )
                        return@synchronized true
                    }
                }
                semanticHistory[semanticKey] = now
            }

            if (lastProcessedKeys.contains(uniqueId)) {
                logDuplicateClassification(
                    classification = WireLog.C_EXACT_DUPLICATE,
                    uniqueId = uniqueId,
                    group = group,
                    disp = disp,
                    rawNotificationText = rawNotificationText,
                    notificationSnapshot = notificationSnapshot
                )
                return@synchronized true
            }
            lastProcessedKeys.add(uniqueId)
            false
        }
        if (shouldSkip) return

        val blockingRisks = OrderAutomationPolicy.blockingRisks(parsed)
        val canAutoReply = OrderAutomationPolicy.canAutoReply(parsed, likelyTruncated, isTag)
        val hasInvalidPickup = !isTag && parsed.failureReason == C_P0
        val suppressPickupGeocode = !isTag && parsed.matchedRules.contains("raw_flow_pickup_to_destination")
        val gridPickup = if (hasInvalidPickup) "地址解析中..." else normPickup
        val gridPickupTarget = if (hasInvalidPickup) "" else parsed.pickupNavigationTarget
        val reviewReason = parserReviewReason(parsed, likelyTruncated, blockingRisks, normDest)

        val order = CapturedOrder(
            id = uniqueId,
            groupName = group,
            dispatcher = disp,
            fullContent = if (likelyTruncated) rawNotificationText else cleanedText,
            roadName = gridPickup,
            destination = normDest,
            remarks = normRemarks,
            orderTime = orderTime,
            isTagMessage = isTag,
            timestamp = receivedAt,
            pendingIntent = pendingIntent,
            lat = if (hasInvalidPickup) null else parsed.pickupLat,
            lng = if (hasInvalidPickup) null else parsed.pickupLng,
            parserFailureReason = parsed.failureReason,
            isLikelyTruncated = likelyTruncated,
            canAutoReply = canAutoReply,
            pickupNavigationTarget = gridPickupTarget,
            suppressPickupGeocode = suppressPickupGeocode,
            ingestSequence = notificationSnapshot?.ingestSequence ?: 0L
        )

        recordRecentOrderEvent(order)

        mainHandler.post {
            OrderRepository.addOrder(applicationContext, order)
            Log.d("SCAN_LATENCY", "grid=${System.currentTimeMillis() - receivedAt}ms group=$group")
        }

        if (!isTag) {
            OrderRepository.sendLogToServer(
                WireLog.SHADOW,
                buildShadowEvidencePacket(
                    order = order,
                    parsed = parsed,
                    rawNotificationText = rawNotificationText,
                    cleanedText = cleanedText,
                    likelyTruncated = likelyTruncated,
                    blockingRisks = blockingRisks,
                    canAutoReply = canAutoReply,
                    reviewReason = reviewReason,
                    notificationSnapshot = notificationSnapshot
                )
            )
        }

        if (!isTag && (!parsed.isSuccess || likelyTruncated || !canAutoReply)) {
            val unicodeInfo = OrderRepository.extractEmojiUnicodes(cleanedText)
            val truncated = if (likelyTruncated) "是" else "否"
            val notificationFieldsDebug = notificationSnapshot?.let(::notificationEvidenceDebug).orEmpty()
            val debugPacket = "【自動報修】\n原文全文: $rawNotificationText\n解析片段: ${parsed.sourceText}\n內容: $cleanedText\n發現符號: $unicodeInfo\n解析上車: $normPickup\n解析下車: $normDest\n發送訂單對象: $disp\n原因: $reviewReason\n風險: ${parsed.riskFlags.joinToString(",")}\n規則: ${parsed.matchedRules.joinToString(",")}\n來源: $group\n疑似通知截斷: $truncated\n通知欄位摘要:\n$notificationFieldsDebug"
            mainHandler.post {
                if (reviewReason == "pickup_only_missing_dropoff") {
                    return@post
                }
                OrderRepository.addFailedParsing(applicationContext, debugPacket)
                OrderRepository.sendLogToServer(WireLog.AUTO_REPORT, debugPacket)
            }
        }
    }

    private fun recordRecentOrderEvent(order: CapturedOrder) {
        if (order.isTagMessage ||
            order.isLikelyTruncated ||
            order.roadName.isBlank() ||
            order.roadName == "地址解析中..."
        ) {
            return
        }
        pruneRecentOrderEvents(order.timestamp)
        recentOrderEvents.addLast(
            CompetitionReplyAuditPolicy.RecentOrderEvent(
                orderId = order.id,
                groupName = order.groupName,
                pickup = order.roadName,
                dropoff = order.destination,
                receivedAt = order.timestamp,
                ingestSequence = order.ingestSequence,
                rawText = order.fullContent
            )
        )
        while (recentOrderEvents.size > 240) recentOrderEvents.removeFirst()
    }

    private fun logClaimReplyEvidenceIfNeeded(snapshot: ResolvedNotificationSnapshot): Boolean {
        val claimCandidate = selectClaimReplyEvidenceCandidate(snapshot) ?: return false
        val assessment = claimCandidate.assessment

        pruneRecentOrderEvents(snapshot.source.receivedAt)
        val candidates = CompetitionReplyAuditPolicy.findRecentOrderCandidates(
            groupName = snapshot.groupName,
            replyReceivedAt = snapshot.source.receivedAt,
            recentOrders = recentOrderEvents.toList(),
            windowMs = CompetitionReplyAuditPolicy.CLAIM_EVIDENCE_WINDOW_MS
        )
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
        val nearbyOrders = candidates.take(6).joinToString(" || ") { order ->
            val deltaMs = snapshot.source.receivedAt - order.receivedAt
            listOf(
                order.orderId.take(16),
                deltaMs.toString(),
                sanitizeAuditText(order.pickup, 80),
                sanitizeAuditText(order.dropoff, 80)
            ).joinToString("|")
        }

        OrderRepository.sendLogToServer(
            WireLog.CLAIM_REPLY,
            listOf(
                WireLog.cls(WireLog.C_SUSPECTED_DRIVER_CLAIM),
                "claim_kind=${assessment.kind}",
                "match_status=$matchStatus",
                "group=${sanitizeAuditText(snapshot.groupName, 120)}",
                "reply_sender=${sanitizeAuditText(snapshot.dispatcher, 80)}",
                "reply_received_at_ms=${snapshot.source.receivedAt}",
                "reply_ingest_sequence=${snapshot.source.ingestSequence}",
                "n1=${candidates.map { it.orderId }.distinct().size}",
                "keyword_matched_order_count=${keywordCandidates.map { it.orderId }.distinct().size}",
                "matched_order_id=${matchedOrder?.orderId?.take(120).orEmpty()}",
                "matched_pickup=${sanitizeAuditText(matchedOrder?.pickup.orEmpty(), 120)}",
                "matched_dropoff=${sanitizeAuditText(matchedOrder?.dropoff.orEmpty(), 120)}",
                "matched_order_received_at_ms=${matchedOrder?.receivedAt ?: 0L}",
                "bid_keyword=${sanitizeAuditText(assessment.bidKeyword.orEmpty(), 80)}",
                "bid_eta=${assessment.bidEtaMinutes ?: ""}",
                "bid_report_eta=${assessment.bidReportEtaMinutes ?: ""}",
                "reply_text_source=${claimCandidate.source}",
                "reply_text=${sanitizeAuditText(claimCandidate.text, 240)}",
                "normalized_reply=${sanitizeAuditText(assessment.normalizedText, 120)}",
                "n2=${sanitizeAuditText(nearbyOrders, 600)}"
            ).joinToString("; ")
        )
        return true
    }

    private fun selectClaimReplyEvidenceCandidate(
        snapshot: ResolvedNotificationSnapshot
    ): ClaimReplyEvidenceCandidate? {
        val orderedCandidates = snapshot.source.candidates
            .sortedWith(
                compareByDescending<NotificationTextCandidate> { claimCandidatePriority(it.source) }
                    .thenBy { it.text.length }
            )
            .plus(NotificationTextCandidate("SELECTED_RAW", snapshot.rawText))
            .distinctBy { "${it.source}:${it.text}" }

        orderedCandidates.forEach { candidate ->
            val assessment = CompetitionReplyAuditPolicy.assessClaimReply(candidate.text)
            if (assessment.isClaimLike) {
                return ClaimReplyEvidenceCandidate(
                    source = candidate.source,
                    text = candidate.text,
                    assessment = assessment
                )
            }
        }
        return null
    }

    private fun claimCandidatePriority(source: String): Int {
        return when (source) {
            "EXTRA_TEXT" -> 60
            "EXTRA_MESSAGES" -> 55
            "EXTRA_BIG_TEXT" -> 45
            "EXTRA_TEXT_LINES" -> 40
            "EXTRA_HISTORIC_MESSAGES" -> 30
            "tickerText" -> 10
            else -> 0
        }
    }

    private fun logDispatchMentionEvidenceIfNeeded(snapshot: ResolvedNotificationSnapshot): Boolean {
        if (!snapshot.rawText.contains("@")) return false
        val userTag = OrderRepository.userTag.trim()
        val mentionsUserTag = NotificationMentionPolicy.isUserTagMention(snapshot.rawText, userTag)
        OrderRepository.sendLogToServer(
            WireLog.DISPATCH_MENTION,
            listOf(
                WireLog.cls(WireLog.C_DISPATCHER_AT_TEXT),
                "group=${sanitizeAuditText(snapshot.groupName, 120)}",
                "dispatcher=${sanitizeAuditText(snapshot.dispatcher, 80)}",
                "notice_received_at_ms=${snapshot.source.receivedAt}",
                "notice_ingest_sequence=${snapshot.source.ingestSequence}",
                "user_tag=${sanitizeAuditText(userTag, 80)}",
                "mentions_user_tag=$mentionsUserTag",
                "notice_text=${sanitizeAuditText(snapshot.rawText, 360)}"
            ).joinToString("; ")
        )
        return true
    }

    private fun logCompetitionReplyIfNeeded(snapshot: ResolvedNotificationSnapshot): Boolean {
        if (!CompetitionReplyAuditPolicy.isSuspectedClaimReply(snapshot.rawText)) return false
        pruneRecentOrderEvents(snapshot.source.receivedAt)
        val matchedOrder = CompetitionReplyAuditPolicy.findRecentOrderMatch(
            groupName = snapshot.groupName,
            replyReceivedAt = snapshot.source.receivedAt,
            recentOrders = recentOrderEvents.toList()
        ) ?: return false
        val deltaMs = snapshot.source.receivedAt - matchedOrder.receivedAt
        OrderRepository.sendLogToServer(
            WireLog.COMPETITION_AUDIT,
            listOf(
                WireLog.cls(WireLog.C_SUSPECTED_CLAIM_REPLY),
                "group=${snapshot.groupName}",
                "reply_sender=${snapshot.dispatcher}",
                "reply_received_at_ms=${snapshot.source.receivedAt}",
                "order_received_at_ms=${matchedOrder.receivedAt}",
                "delta_ms=$deltaMs",
                "delta_sec_0_1=${CompetitionReplyAuditPolicy.formatDeltaSeconds(deltaMs)}",
                "reply_ingest_sequence=${snapshot.source.ingestSequence}",
                "order_ingest_sequence=${matchedOrder.ingestSequence}",
                "order_id=${matchedOrder.orderId.take(120)}",
                "pickup=${matchedOrder.pickup}",
                "dropoff=${matchedOrder.dropoff}",
                "reply_text=${snapshot.rawText.replace("\n", " ").take(240)}",
                "order_raw=${matchedOrder.rawText.replace("\n", " ").take(240)}"
            ).joinToString("; ")
        )
        return true
    }

    private fun pruneRecentOrderEvents(now: Long) {
        while (recentOrderEvents.isNotEmpty() &&
            now - recentOrderEvents.first().receivedAt > CompetitionReplyAuditPolicy.CLAIM_EVIDENCE_WINDOW_MS
        ) {
            recentOrderEvents.removeFirst()
        }
    }

    private fun sanitizeAuditText(value: String, limit: Int): String {
        return value
            .replace("\r", " ")
            .replace("\n", " ")
            .replace(";", " ")
            .replace("\\s+".toRegex(), " ")
            .trim()
            .take(limit)
    }

    private fun logDuplicateClassification(
        classification: String,
        uniqueId: String,
        group: String,
        disp: String,
        rawNotificationText: String,
        notificationSnapshot: NotificationSnapshot?
    ) {
        OrderRepository.sendLogToServer(
            WireLog.DUPLICATE_CLASSIFICATION,
            listOf(
                "${WireLog.F_CLASSIFICATION}=$classification",
                "order_id=${uniqueId.take(120)}",
                "ingest_sequence=${notificationSnapshot?.ingestSequence ?: 0L}",
                "notification_key=${notificationSnapshot?.key.orEmpty().take(160)}",
                "group=$group",
                "dispatcher=$disp",
                "excerpt=${rawNotificationText.replace("\n", " ").take(240)}"
            ).joinToString("; ")
        )
    }

    private fun parserReviewReason(
        parsed: ParsedOrder,
        likelyTruncated: Boolean,
        blockingRisks: List<OrderRiskFlag>,
        normalizedDestination: String
    ): String {
        return when {
            likelyTruncated -> "notification_truncated"
            blockingRisks.size == 1 &&
                blockingRisks.contains(OrderRiskFlag.R3) &&
                normalizedDestination.isBlank() &&
                parsed.isSuccess -> "pickup_only_missing_dropoff"
            blockingRisks.isNotEmpty() -> "p1:${blockingRisks.joinToString(",")}"
            !parsed.isSuccess -> parsed.failureReason ?: "p2"
            else -> "auto_eligible"
        }
    }

    private fun buildShadowEvidencePacket(
        order: CapturedOrder,
        parsed: ParsedOrder,
        rawNotificationText: String,
        cleanedText: String,
        likelyTruncated: Boolean,
        blockingRisks: List<OrderRiskFlag>,
        canAutoReply: Boolean,
        reviewReason: String,
        notificationSnapshot: NotificationSnapshot?
    ): String {
        val sourceQuality = when {
            likelyTruncated -> "SOURCE_SUSPECTED_TRUNCATED"
            rawNotificationText.contains("...") || rawNotificationText.contains("…") -> "SOURCE_SUSPECTED_TRUNCATED"
            notificationSnapshot?.evidence?.summaryText?.contains("則新訊息") == true -> "SOURCE_GROUP_SUMMARY"
            else -> "SOURCE_COMPLETE"
        }
        val finalDecision = when {
            sourceQuality == "SOURCE_GROUP_SUMMARY" -> "HOLD"
            likelyTruncated -> "MANUAL_REVIEW"
            !parsed.isSuccess -> "MANUAL_REVIEW"
            blockingRisks.isNotEmpty() -> "MANUAL_REVIEW"
            canAutoReply -> "AUTO_CANDIDATE"
            else -> WireLog.reason({ WireLog.dbg("PREFILL", "HOLD") }, WireLog.R_PREFILL_HOLD)
        }
        val notificationFieldsDebug = notificationSnapshot?.let(::notificationEvidenceDebug).orEmpty()
        return listOf(
            "ShadowEvidence",
            "ingest_sequence=${order.ingestSequence}",
            "notification_key=${notificationSnapshot?.key.orEmpty().take(160)}",
            WireLog.dup(WireLog.D_UNIQUE),
            "order_id=${order.id.take(120)}",
            "received_at=${order.timestamp}",
            "group=${order.groupName}",
            "dispatcher=${order.dispatcher}",
            "source_quality=$sourceQuality",
            "selected_raw=$rawNotificationText",
            "parsed_source=${parsed.sourceText}",
            "cleaned_text=$cleanedText",
            "pickup=${parsed.pickup}",
            "dropoff=${parsed.destination}",
            "time=${parsed.orderTime}",
            "remarks=${parsed.remarks}",
            "pickup_confidence=${parsed.pickupConfidence}",
            "dropoff_confidence=${parsed.dropoffConfidence}",
            "k1=${parsed.riskFlags.joinToString(",")}",
            "k2=${blockingRisks.joinToString(",")}",
            "matched_rules=${parsed.matchedRules.joinToString(",")}",
            "dropoff_candidates=${parsed.dropoffCandidates.joinToString(" | ") { "${it.text}/${it.confidence}/${it.sourceRule}" }}",
            "k3=${parsed.failureReason.orEmpty()}",
            "likely_truncated=$likelyTruncated",
            "can_auto_reply=$canAutoReply",
            "review_reason=$reviewReason",
            "final_decision=$finalDecision",
            "final_action=GRID_RECORD_ONLY",
            "notification_fields:",
            notificationFieldsDebug
        ).joinToString("\n").take(16000)
    }

    private fun isLikelyTruncatedNotification(rawNotificationText: String, parsed: ParsedOrder): Boolean {
        val normalized = preNormalizeTags(rawNotificationText)
        val compact = normalized.replace("\\s+".toRegex(), "")
        if (compact.contains("...") || compact.contains("…")) return true
        if (parsed.isSuccess && parsed.destination.isNotBlank()) return false
        val hasMwHeader = compact.contains("MW市區單")
        val hasPickupCue = normalized.contains("[P_TAG]") || normalized.contains("上車")
        val hasDestinationCue = normalized.contains("[D_TAG]") ||
            normalized.contains("下車") ||
            normalized.contains("目地") ||
            normalized.contains("目的")
        val pickupTail = Regex("\\[P_TAG\\][：:●\\s]*([^\\n]+)").find(normalized)
            ?.groupValues
            ?.getOrNull(1)
            ?.trim()
            .orEmpty()
        val shortPickupTail = pickupTail.isNotEmpty() &&
            pickupTail.length <= 2 &&
            pickupTail.none { it.isDigit() }

        return (hasMwHeader && hasPickupCue && !hasDestinationCue) || shortPickupTail
    }

    private fun sendOrderToRepository(sbn: StatusBarNotification, group: String, disp: String, text: String, isTag: Boolean) {
        Handler(Looper.getMainLooper()).post {
            val cleanedText = filterNoise(text, group)
            if (cleanedText.isBlank()) return@post

            var pickup: String? = null
            var destination = ""
            var orderTime = ""
            var remarks = ""

            if (isTag) {
                val tag = OrderRepository.userTag
                pickup = text.substringAfter(tag).trim().ifEmpty { "狀態變更" }
            } else {
                orderTime = extractOrderTime(text)
                val (p, d, r) = extractLocationsV6(cleanedText, orderTime)
                pickup = p
                destination = d
                remarks = r
            }

            val normPickup = normalizeLocation(pickup ?: "地址解析中...")
            val normDest = normalizeLocation(destination)
            val normRemarks = filterNoise(remarks)

            if (!isTag && (normPickup == "地址解析中..." || normPickup.isEmpty())) {
                val unicodeInfo = OrderRepository.extractEmojiUnicodes(cleanedText)
                val debugPacket = "【自動報修】\n原文全文: $text\n解析片段: $cleanedText\n內容: $cleanedText\n發現符號: $unicodeInfo\n解析上車: $normPickup\n解析下車: $normDest\n來源: $group"
                OrderRepository.addFailedParsing(applicationContext, debugPacket)
                OrderRepository.sendLogToServer(WireLog.AUTO_REPORT, debugPacket)
            }

            if (!isTag && normPickup != "地址解析中..." && normPickup.isNotEmpty()) {
                val pKey = normPickup.take(16)
                val dKey = normDest.take(10)
                val semanticKey = "${group}_${pKey}_${dKey}"
                val now = System.currentTimeMillis()
                if (semanticHistory.containsKey(semanticKey)) {
                    val lastTime = semanticHistory[semanticKey] ?: 0L
                    if (now - lastTime < 60000) return@post
                }
                semanticHistory[semanticKey] = now
            }

            val contentHash = cleanedText.hashCode().toString()
            val uniqueId = if (isTag) "TAG_${group}_$contentHash" else "ORD_${group}_$contentHash"
            if (lastProcessedKeys.contains(uniqueId)) return@post
            lastProcessedKeys.add(uniqueId)

            OrderRepository.addOrder(applicationContext, CapturedOrder(
                id = uniqueId,
                groupName = group,
                dispatcher = disp,
                fullContent = cleanedText,
                roadName = normPickup,
                destination = normDest,
                remarks = normRemarks,
                orderTime = orderTime,
                isTagMessage = isTag,
                timestamp = System.currentTimeMillis(),
                pendingIntent = sbn.notification.contentIntent
            ))
        }
    }

    private fun isLikelyAddress(text: String): Boolean {
        val t = text.trim()
        if (t.length <= 1) return false
        val chatBlacklist = listOf("你", "我", "他", "妳", "您", "通知", "告訴", "記得", "回報", "到了", "確認", "知道", "刷卡", "請拉", "叫車", "月費")
        if (chatBlacklist.any { t.startsWith(it) || t == it }) return false
        if (t.contains("司機") || t.contains("車型") || t.contains("車號") || t.contains("車牌") || t.contains("車色")) return false
        val keywords = listOf("路", "街", "大道", "段", "號", "區", "市", "站", "機場", "航廈", "長庚", "馬偕", "錢櫃", "星聚點", "Singgo", "享溫馨", "海底撈", "薇閤")
        return keywords.any { t.contains(it) }
    }

    private fun normalizeLocation(raw: String): String {
        var text = raw.trim()
        text = text.replace(Regex("^[⬆️⬇️📍🚩\\[P_TAG\\]\\[D_TAG\\]●：:!！]+"), "").trim()
        val maps = mapOf("桃機" to "桃園機場", "松機" to "松山機場", "一航" to "第一航廈", "二航" to "第二航廈")
        maps.forEach { (k, v) -> if (text.contains(k)) text = text.replace(k, v) }
        return text
    }

    private fun filterNoise(text: String, groupName: String = ""): String {
        var cleaned = text

        // [新增]：動態 Unicode 正則過濾 (從 A 機資料庫獲取)
        OrderRepository.dynamicNoiseRegex?.let { regex ->
            cleaned = cleaned.replace(regex, "")
        }

        val noiseKeywords = listOf(
            "回10%", "回15%", "回20%", "徵司機", "🈲", "走最短", "先收車資",
            "司機：", "駕駛：", "車號：", "Line名字", "整合單", "月費", "勿擅自未收款",
            "• • •", "🌈", "➸", "⌁⌁", "派車單", "喊單", "無條", "代號", "喊單請加上"
        )
        val separatorRegex = "[-=➖━─—]{3,}".toRegex()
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

        if (filteredLines.isNotEmpty() && groupName.isNotEmpty()) {
            val logMessage = "群組: $groupName\n已過濾行: ${filteredLines.joinToString(" | ")}"
            OrderRepository.sendLogToServer(WireLog.FILTERED_NOISE, logMessage)
        }

        return resultLines.joinToString("\n")
    }

    private fun extractOrderTime(content: String): String {
        val timeRegex = "(\\d{1,2}[/：:]\\d{1,2}\\s*)?(\\d{1,2}[:：]\\d{2})".toRegex()
        val match = timeRegex.find(content)
        return match?.value?.trim() ?: ""
    }

    private fun extractLocationsV6(content: String, extractedTime: String): Triple<String?, String, String> {
        var pickup: String? = null
        var dest = ""
        val lines = content.lines().map { it.trim() }.filter { it.isNotEmpty() }
        val usedLineIndices = mutableSetOf<Int>()

        val pLabel = "(?:\\[P_TAG\\]|上車|上：|上:)[：:●]?\\s*(.*)".toRegex()
        val dLabel = "(?:\\[D_TAG\\]|下車|下：|下:)[：:●]?\\s*(.*)".toRegex()

        lines.forEachIndexed { index, line ->
            val pMatch = pLabel.find(line)
            if (pMatch != null && pickup == null) { pickup = pMatch.groupValues[1].trim(); usedLineIndices.add(index) }
            val dMatch = dLabel.find(line)
            if (dMatch != null && dest.isEmpty()) { dest = dMatch.groupValues[1].trim(); usedLineIndices.add(index) }
        }

        if (pickup == null || dest.isEmpty()) {
            val flowPattern = "([^\\s\\n]+)\\s*(?:到|要去|前往|去下|下|->)\\s*([^\\n\\s]+)".toRegex()
            lines.forEachIndexed { index, line ->
                flowPattern.find(line)?.let {
                    val pRaw = it.groupValues[1].trim()
                    val dRaw = it.groupValues[2].trim()
                    if (isLikelyAddress(pRaw) || isLikelyAddress(dRaw)) {
                        if (pickup == null) pickup = pRaw
                        if (dest.isEmpty()) dest = dRaw
                        usedLineIndices.add(index)
                    }
                }
            }
        }

        if (pickup == null) {
            for (i in lines.indices) {
                if (usedLineIndices.contains(i)) continue
                if (isLikelyAddress(lines[i])) { pickup = lines[i].trim(); usedLineIndices.add(i); break }
            }
            if (dest.isEmpty()) {
                for (i in lines.indices) {
                    if (usedLineIndices.contains(i)) continue
                    if (isLikelyAddress(lines[i])) { dest = lines[i].trim(); usedLineIndices.add(i); break }
                }
            }
        }

        val remarks = lines.filterIndexed { index, line ->
            val isUsed = usedLineIndices.contains(index)
            val isTimeLine = extractedTime.isNotEmpty() && line.contains(extractedTime)
            !isUsed && !isTimeLine
        }.joinToString(" ")

        return Triple(pickup, dest, remarks)
    }

    private fun isLikelyOrder(text: String): Boolean {
        if (text.contains("@") && !text.contains("[P_TAG]") && !text.contains("📍") && !text.contains("上車")) return false
        val chatKeywords = listOf("通知", "告訴", "記得", "回報", "到了", "收到", "請拉", "刷卡")
        if (chatKeywords.any { text.contains(it) }) return false
        val patterns = listOf("路", "街", "大道", "段", "號", "區", "市", "站", "機場", "航廈", "酒店", "飯店")
        return patterns.any { text.contains(it) } || Regex("^[GCMWKMＹＭA-Z][\\s\\d]").containsMatchIn(text)
    }

    private fun splitIntegratedOrders(text: String): List<String> {
        val pattern = "(?m)\\n\\s*\\n|(?m)(?=^[GCMWKMＹＭA-Z][\\s\\u4e00-\\u9fa5\\d])|(?m)(?=^\\d{4}\\b)"
        val parts = text.split(Regex(pattern)).map { it.trim() }.filter { it.isNotEmpty() }
        return if (parts.size > 1) parts else listOf(text)
    }

    companion object {
        private const val MESSAGE_TEXT_KEY: String = "text"
        private const val MESSAGE_TIME_KEY: String = "time"

        fun requestRebind(context: Context) {
            try {
                NotificationListenerService.requestRebind(android.content.ComponentName(context, A1::class.java))
            } catch (e: Exception) {}
        }
    }
}
