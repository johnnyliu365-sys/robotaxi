package com.robotaxi.eventsourcing

interface EventStore {
    fun append(event: RawLineEvent): String
    fun loadGroupEvents(groupId: String, sinceMs: Long? = null): List<RawLineEvent>
}

interface LineEventParser {
    fun parse(raw: RawLineEvent): ParsedLineEvent
}

interface OrderStateMachine {
    fun transition(ctx: GroupRuntimeContext, event: ParsedLineEvent): StateTransitionResult
}

interface RuleEngine {
    fun evaluate(ctx: GroupRuntimeContext, event: ParsedLineEvent): List<GridAction>
}

interface ContextResolver {
    fun apply(ctx: GroupRuntimeContext, event: ParsedLineEvent): GroupRuntimeContext
    fun replay(groupId: String, events: List<RawLineEvent>, initialCtx: GroupRuntimeContext? = null): GroupRuntimeContext
}

data class StateTransitionResult(
    val context: GroupRuntimeContext,
    val updatedOrders: List<OrderState>,
    val auditEntries: List<AuditEntry>,
    val actions: List<GridAction>
)

sealed class GridAction {
    data class UpsertOrder(val order: OrderState) : GridAction()
    data class MergeDuplicate(val keptOrderId: String, val mergedEventId: String, val reason: String) : GridAction()
    data class MarkDispatched(val orderId: String, val confidence: Double, val reason: String) : GridAction()
    data class RemoveOrder(val orderId: String, val confidence: Double, val reason: String) : GridAction()
    data class NeedsReview(val eventId: String, val reason: String) : GridAction()
}
