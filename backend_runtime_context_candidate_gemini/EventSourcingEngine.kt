package com.robotaxi.eventsourcing

import java.security.MessageDigest

private const val DUPLICATE_WINDOW_MS = 60_000L
private const val HIGH_CONFIDENCE_REMOVAL_THRESHOLD = 0.95

/**
 * Pure Kotlin implementation of the Event Sourcing Runtime Context.
 * Designed for backend-side replay and audit.
 */

class DefaultLineEventParser : LineEventParser {
    override fun parse(raw: RawLineEvent): ParsedLineEvent {
        val text = raw.rawText.trim()
        val lines = text.lines().map { it.trim() }.filter { it.isNotEmpty() }

        val type = determineEventType(text, lines)
        val (pickup, dropoff, _) = extractOrderDetails(type, lines)

        val fingerprint = if (pickup != null) {
            generateFingerprint(raw.groupId, pickup, dropoff)
        } else null

        return ParsedLineEvent(
            raw = raw,
            type = type,
            orderFingerprint = fingerprint,
            pickupText = pickup,
            dropoffText = dropoff,
            etaText = null, // Future: extract ETA from bids
            bidKeyword = null,
            confidence = calculateInitialConfidence(type, text),
            riskFlags = emptyList()
        )
    }

    private fun determineEventType(text: String, lines: List<String>): LineEventType {
        return when {
            isRefreshCommand(text) -> LineEventType.REFRESH_ACTIVE_POOL
            isDispatchNotice(text) -> LineEventType.DISPATCH_NOTICE
            lines.any { it.contains("⬇️") } -> LineEventType.ORDER_CANDIDATE // Integrated order split cue
            lines.isNotEmpty() -> LineEventType.ORDER_CANDIDATE
            else -> LineEventType.UNKNOWN
        }
    }

    private fun isRefreshCommand(text: String): Boolean {
        return text.contains("以上派出") || text.contains("以下重整")
    }

    private fun isDispatchNotice(text: String): Boolean {
        return text.contains("派出") || text.contains("得標")
    }

    private fun extractOrderDetails(type: LineEventType, lines: List<String>): Triple<String?, String?, String?> {
        if (type != LineEventType.ORDER_CANDIDATE) return Triple(null, null, null)

        // Integrated-order protection: if "⬇️" is present, don't use simple two-address logic
        val hasIntegratedCue = lines.any { it.contains("⬇️") }
        
        return if (!hasIntegratedCue && (lines.size == 2 || lines.size == 3)) {
            // Two-Address Plain Order Rule
            Triple(lines[0], lines[1], if (lines.size == 3) lines[2] else null)
        } else {
            // Fallback or Integrated order
            Triple(lines.getOrNull(0), null, null)
        }
    }

    private fun generateFingerprint(groupId: String, pickup: String, dropoff: String?): String {
        val normalizedPickup = pickup.normalize()
        val normalizedDropoff = dropoff?.normalize() ?: ""
        return "${groupId}_${normalizedPickup}_${normalizedDropoff}"
    }

    private fun String.normalize() = this.replace(Regex("[\\s\\p{Punct}]+"), "")

    private fun calculateInitialConfidence(type: LineEventType, text: String): Double {
        return when (type) {
            LineEventType.UNKNOWN -> 0.1
            LineEventType.DRIVER_REPORT -> 0.8
            LineEventType.DISPATCH_NOTICE -> if (text.length < 10) 0.5 else 0.9
            else -> 0.9
        }
    }
}

class DefaultRuleEngine : RuleEngine {
    override fun evaluate(ctx: GroupRuntimeContext, event: ParsedLineEvent): List<GridAction> {
        val actions = mutableListOf<GridAction>()

        when (event.type) {
            LineEventType.ORDER_CANDIDATE -> handleOrderCandidate(ctx, event, actions)
            LineEventType.DISPATCH_NOTICE -> handleDispatchNotice(event, actions)
            LineEventType.REFRESH_ACTIVE_POOL -> { /* Handled by state machine context reset */ }
            LineEventType.DRIVER_REPORT -> { /* Noise/Audit only */ }
            else -> {}
        }

        return actions
    }

    private fun handleOrderCandidate(ctx: GroupRuntimeContext, event: ParsedLineEvent, actions: MutableList<GridAction>) {
        val fingerprint = event.orderFingerprint ?: return
        
        // 1. Exact Fingerprint Match
        val exactMatch = ctx.activeOrders.values.find { it.fingerprint == fingerprint }
        if (exactMatch != null) {
            actions.add(GridAction.MergeDuplicate(exactMatch.orderId, event.raw.eventId, "exact_fingerprint_match"))
            return
        }

        // 2. Pickup-only matches complete order rule
        // same group + same normalized pickup + within 60s
        val eventPickup = event.pickupText?.normalize()
        val eventHasDropoff = !event.dropoffText.isNullOrBlank()
        val pickupMatch = ctx.activeOrders.values.find {
            it.groupId == event.raw.groupId &&
            it.pickupText.normalize() == eventPickup &&
            Math.abs(it.firstSeenAtMs - event.raw.receivedAtMs) <= DUPLICATE_WINDOW_MS &&
            it.hasDropoff() &&
            !eventHasDropoff
        }

        if (pickupMatch != null) {
            actions.add(GridAction.MergeDuplicate(pickupMatch.orderId, event.raw.eventId, "pickup_only_matches_complete_order"))
            return
        }

        // 3. New Order
        val deterministicId = generateDeterministicOrderId(event)
        val newOrder = OrderState(
            orderId = deterministicId,
            groupId = event.raw.groupId,
            fingerprint = fingerprint,
            pickupText = event.pickupText ?: "",
            dropoffText = event.dropoffText,
            remarks = null,
            state = OrderLifecycleState.ACTIVE,
            firstSeenAtMs = event.raw.receivedAtMs,
            lastUpdatedAtMs = event.raw.receivedAtMs,
            sourceEventIds = listOf(event.raw.eventId)
        )
        actions.add(GridAction.UpsertOrder(newOrder))
    }

    private fun handleDispatchNotice(event: ParsedLineEvent, actions: MutableList<GridAction>) {
        actions.add(GridAction.NeedsReview(event.raw.eventId, "dispatch_notice_observed_without_rule_profile_removal"))
    }

    private fun generateDeterministicOrderId(event: ParsedLineEvent): String {
        val input = "${event.raw.groupId}_${event.orderFingerprint}_${event.raw.receivedAtMs}"
        return MessageDigest.getInstance("SHA-256")
            .digest(input.toByteArray())
            .joinToString("") { "%02x".format(it) }
            .take(16)
    }

    private fun String.normalize() = this.replace(Regex("[\\s\\p{Punct}]+"), "")

    private fun OrderState.hasDropoff() = !dropoffText.isNullOrBlank()
}

class DefaultOrderStateMachine(
    private val ruleEngine: RuleEngine
) : OrderStateMachine {

    override fun transition(ctx: GroupRuntimeContext, event: ParsedLineEvent): StateTransitionResult {
        val actions = ruleEngine.evaluate(ctx, event)
        var currentCtx = ctx
        val updatedOrders = mutableListOf<OrderState>()
        val auditEntries = mutableListOf<AuditEntry>()

        // Specific REFRESH logic
        if (event.type == LineEventType.REFRESH_ACTIVE_POOL) {
            val prevPoolSize = currentCtx.activeOrders.size
            currentCtx = currentCtx.copy(lastRefreshAtMs = event.raw.receivedAtMs)
            auditEntries.add(AuditEntry(
                sourceEventId = event.raw.eventId,
                orderId = null,
                previousState = null,
                nextState = null,
                reason = "REFRESH_ACTIVE_POOL observed; preserved $prevPoolSize active orders pending rule-profile rebuild",
                confidence = 1.0,
                ruleProfileId = ctx.ruleProfileId,
                timestampMs = event.raw.receivedAtMs
            ))
        }

        actions.forEach { action ->
            when (action) {
                is GridAction.UpsertOrder -> {
                    val newPool = currentCtx.activeOrders.toMutableMap()
                    newPool[action.order.orderId] = action.order
                    currentCtx = currentCtx.copy(activeOrders = newPool)
                    updatedOrders.add(action.order)
                    auditEntries.add(createAudit(event, action.order.orderId, null, action.order.state, "New Order Created", 1.0, ctx.ruleProfileId))
                }
                is GridAction.MergeDuplicate -> {
                    val existing = currentCtx.activeOrders[action.keptOrderId]
                    if (existing != null) {
                        val merged = existing.copy(
                            sourceEventIds = (existing.sourceEventIds + action.mergedEventId).distinct(),
                            lastUpdatedAtMs = event.raw.receivedAtMs
                        )
                        val newPool = currentCtx.activeOrders.toMutableMap()
                        newPool[merged.orderId] = merged
                        currentCtx = currentCtx.copy(activeOrders = newPool)
                        updatedOrders.add(merged)
                        auditEntries.add(createAudit(event, merged.orderId, existing.state, merged.state, action.reason, 1.0, ctx.ruleProfileId))
                    }
                }
                is GridAction.MarkDispatched -> {
                    val existing = currentCtx.activeOrders[action.orderId]
                    if (existing != null) {
                        if (action.confidence < HIGH_CONFIDENCE_REMOVAL_THRESHOLD) {
                            auditEntries.add(createAudit(
                                event,
                                action.orderId,
                                existing.state,
                                OrderLifecycleState.NEEDS_REVIEW,
                                "blocked_low_confidence_dispatch_removal:${action.reason}",
                                action.confidence,
                                ctx.ruleProfileId
                            ))
                            return@forEach
                        }
                        val dispatched = existing.copy(
                            state = OrderLifecycleState.DISPATCHED,
                            lastUpdatedAtMs = event.raw.receivedAtMs
                        )
                        val newPool = currentCtx.activeOrders.toMutableMap()
                        newPool.remove(action.orderId) // Remove from ACTIVE pool as per spec
                        currentCtx = currentCtx.copy(activeOrders = newPool)
                        updatedOrders.add(dispatched)
                        auditEntries.add(createAudit(event, dispatched.orderId, existing.state, dispatched.state, action.reason, action.confidence, ctx.ruleProfileId))
                    }
                }
                is GridAction.RemoveOrder -> {
                    val existing = currentCtx.activeOrders[action.orderId]
                    if (existing != null) {
                        if (action.confidence < HIGH_CONFIDENCE_REMOVAL_THRESHOLD) {
                            auditEntries.add(createAudit(
                                event,
                                action.orderId,
                                existing.state,
                                OrderLifecycleState.NEEDS_REVIEW,
                                "blocked_low_confidence_remove:${action.reason}",
                                action.confidence,
                                ctx.ruleProfileId
                            ))
                            return@forEach
                        }
                        val newPool = currentCtx.activeOrders.toMutableMap()
                        newPool.remove(action.orderId)
                        currentCtx = currentCtx.copy(activeOrders = newPool)
                        auditEntries.add(createAudit(event, action.orderId, existing.state, OrderLifecycleState.REMOVED, action.reason, action.confidence, ctx.ruleProfileId))
                    }
                }
                is GridAction.NeedsReview -> {
                    auditEntries.add(createAudit(event, null, null, OrderLifecycleState.NEEDS_REVIEW, action.reason, 0.5, ctx.ruleProfileId))
                }
            }
        }

        return StateTransitionResult(currentCtx, updatedOrders, auditEntries, actions)
    }

    private fun createAudit(event: ParsedLineEvent, orderId: String?, prev: OrderLifecycleState?, next: OrderLifecycleState?, reason: String, conf: Double, profileId: String) = AuditEntry(
        sourceEventId = event.raw.eventId,
        orderId = orderId,
        previousState = prev,
        nextState = next,
        reason = reason,
        confidence = conf,
        ruleProfileId = profileId,
        timestampMs = event.raw.receivedAtMs
    )
}

class DefaultContextResolver(
    private val parser: LineEventParser,
    private val stateMachine: OrderStateMachine
) : ContextResolver {

    override fun apply(ctx: GroupRuntimeContext, event: ParsedLineEvent): GroupRuntimeContext {
        return stateMachine.transition(ctx, event).context
    }

    override fun replay(groupId: String, events: List<RawLineEvent>, initialCtx: GroupRuntimeContext?): GroupRuntimeContext {
        var currentCtx = initialCtx ?: GroupRuntimeContext(
            tenantId = "system", boardId = "system", groupId = groupId,
            groupRole = "resolver", ruleProfileId = "default",
            activeOrders = emptyMap(), activeBids = emptyList(), lastRefreshAtMs = null
        )

        events.sortedWith(
            compareBy<RawLineEvent> { it.receivedAtMs }
                .thenBy { it.ingestSequence ?: 0L }
                .thenBy { it.eventId }
        ).forEach { raw ->
            val parsed = parser.parse(raw)
            currentCtx = apply(currentCtx, parsed)
        }

        return currentCtx
    }
}
