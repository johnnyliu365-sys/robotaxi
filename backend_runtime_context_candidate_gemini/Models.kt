package com.robotaxi.eventsourcing

enum class LineEventType {
    ORDER_CANDIDATE,
    ORDER_UPDATE,
    BID,
    DISPATCH_NOTICE,
    REFRESH_ACTIVE_POOL,
    DRIVER_REPORT,
    NOISE,
    UNKNOWN
}

data class RawLineEvent(
    val eventId: String,
    val tenantId: String,
    val boardId: String,
    val groupId: String,
    val groupName: String,
    val senderDisplayName: String,
    val senderId: String?,
    val rawText: String,
    val notificationKey: String?,
    val lineMessageId: String?,
    val ingestSequence: Long?,
    val receivedAtMs: Long,
    val sourceQuality: String
)

data class ParsedLineEvent(
    val raw: RawLineEvent,
    val type: LineEventType,
    val orderFingerprint: String?,
    val pickupText: String?,
    val dropoffText: String?,
    val etaText: String?,
    val bidKeyword: String?,
    val confidence: Double,
    val riskFlags: List<String>
)

enum class OrderLifecycleState {
    ACTIVE,
    UPDATED,
    DUPLICATE_MERGED,
    DISPATCHED,
    EXPIRED,
    REMOVED,
    NEEDS_REVIEW
}

data class OrderState(
    val orderId: String,
    val groupId: String,
    val fingerprint: String,
    val pickupText: String,
    val dropoffText: String?,
    val remarks: String?,
    val state: OrderLifecycleState,
    val firstSeenAtMs: Long,
    val lastUpdatedAtMs: Long,
    val sourceEventIds: List<String>
)

data class BidEvent(
    val eventId: String,
    val orderId: String?,
    val driverId: String?,
    val driverDisplayName: String,
    val keyword: String?,
    val etaMinutes: Int?,
    val receivedAtMs: Long
)

data class GroupRuntimeContext(
    val tenantId: String,
    val boardId: String,
    val groupId: String,
    val groupRole: String,
    val ruleProfileId: String,
    val activeOrders: Map<String, OrderState>,
    val activeBids: List<BidEvent>,
    val lastRefreshAtMs: Long?
)

data class AuditEntry(
    val sourceEventId: String,
    val orderId: String?,
    val previousState: OrderLifecycleState?,
    val nextState: OrderLifecycleState?,
    val reason: String,
    val confidence: Double,
    val ruleProfileId: String,
    val timestampMs: Long
)
