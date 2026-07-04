package com.example.myapplication

import android.app.PendingIntent
import android.content.Context
import android.provider.Settings
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import android.util.Log
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.net.URI
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.*
import java.util.concurrent.TimeUnit
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

class CapturedOrder(
    val id: String,
    val groupName: String,
    val dispatcher: String,
    val fullContent: String,
    val roadName: String,
    val destination: String = "",
    val remarks: String = "",
    val orderTime: String = "",
    val isTagMessage: Boolean = false,
    val timestamp: Long,
    val pendingIntent: PendingIntent? = null,
    val lat: Double? = null,
    val lng: Double? = null,
    val parserFailureReason: String? = null,
    val isLikelyTruncated: Boolean = false,
    val canAutoReply: Boolean = true,
    val pickupNavigationTarget: String = "",
    val suppressPickupGeocode: Boolean = false,
    val ingestSequence: Long = 0L,
    val dropoffLat: Double? = null,
    val dropoffLng: Double? = null
) {
    fun copy(
        id: String = this.id,
        groupName: String = this.groupName,
        dispatcher: String = this.dispatcher,
        fullContent: String = this.fullContent,
        roadName: String = this.roadName,
        destination: String = this.destination,
        remarks: String = this.remarks,
        orderTime: String = this.orderTime,
        isTagMessage: Boolean = this.isTagMessage,
        timestamp: Long = this.timestamp,
        pendingIntent: PendingIntent? = this.pendingIntent,
        lat: Double? = this.lat,
        lng: Double? = this.lng,
        parserFailureReason: String? = this.parserFailureReason,
        isLikelyTruncated: Boolean = this.isLikelyTruncated,
        canAutoReply: Boolean = this.canAutoReply,
        pickupNavigationTarget: String = this.pickupNavigationTarget,
        suppressPickupGeocode: Boolean = this.suppressPickupGeocode,
        ingestSequence: Long = this.ingestSequence,
        dropoffLat: Double? = this.dropoffLat,
        dropoffLng: Double? = this.dropoffLng
    ): CapturedOrder {
        return CapturedOrder(
            id = id,
            groupName = groupName,
            dispatcher = dispatcher,
            fullContent = fullContent,
            roadName = roadName,
            destination = destination,
            remarks = remarks,
            orderTime = orderTime,
            isTagMessage = isTagMessage,
            timestamp = timestamp,
            pendingIntent = pendingIntent,
            lat = lat,
            lng = lng,
            parserFailureReason = parserFailureReason,
            isLikelyTruncated = isLikelyTruncated,
            canAutoReply = canAutoReply,
            pickupNavigationTarget = pickupNavigationTarget,
            suppressPickupGeocode = suppressPickupGeocode,
            ingestSequence = ingestSequence,
            dropoffLat = dropoffLat,
            dropoffLng = dropoffLng
        )
    }
}

data class DynamicTag(val pattern: String, val type: String)

data class RuntimeOrderState(
    val orderId: String,
    val state: String,
    val stateReason: String = "",
    val confidence: Double = 0.0,
    val lastUpdatedAtMs: Long = 0L,
    val auditTimestampMs: Long = 0L
)

data class BackendOrderDecision(
    val isOrder: Boolean,
    val pickup: String = "",
    val dropoff: String = "",
    val remarks: String = "",
    val orderTime: String = "",
    val orderTimeType: String = "unknown",
    val confidence: Double = 0.0,
    val canAutoReply: Boolean = false,
    val likelyTruncated: Boolean = false,
    val riskFlags: List<String> = emptyList(),
    val matchedRules: List<String> = emptyList(),
    val failureReason: String = "",
    val orderType: String = "unknown"
)

data class BackendNotificationDecisionResult(
    val status: String,
    val source: String = "backend",
    val parserVersion: String = "",
    val decisionId: String = "",
    val orders: List<BackendOrderDecision> = emptyList(),
    val errorMessage: String = ""
)

data class TaggedMentionMessage(
    val id: String,
    val groupName: String,
    val dispatcher: String,
    val message: String,
    val rawText: String,
    val timestamp: Long
)

enum class TrackingMode {
    STATIONARY, CLICKED, MOVING
}

enum class OrderDisplayMode {
    A, H, N, F
}

enum class UiDisplaySize {
    COMPACT, STANDARD, LARGE
}

object OrderRepository {
    const val READY_REPLY_TEXT = "\u6e96"
    const val LATE_5_REPLY_TEXT = "\u665a5"
    const val LATE_10_REPLY_TEXT = "\u665a10"

    private data class AttemptRecord(
        val attemptId: String,
        val orderId: String,
        var receivedAt: Long = 0L,
        var gridShownAt: Long = 0L,
        var userClickedAt: Long = 0L,
        var etaReadyAt: Long = 0L,
        var sendResult: String = "",
        var holdReason: String = "",
        var fallback: String = "",
        var etaSource: String = "",
        var groupName: String = ""
    )

    private data class EtaGeocodeTrace(
        val status: String,
        val formattedAddress: String = "",
        val lat: Double? = null,
        val lng: Double? = null,
        val placeId: String = "",
        val error: String = ""
    )

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS) 
        .readTimeout(10, TimeUnit.SECONDS)
        .build()
    private val etaClient = client.newBuilder()
        .callTimeout(4, TimeUnit.SECONDS)
        .build()
    private val decisionClient = client.newBuilder()
        .callTimeout(1800, TimeUnit.MILLISECONDS)
        .build()
    private val diagnosticScope = CoroutineScope(Dispatchers.IO)

    private val BASE_URL = SecurityPolicy.buildString(BuildConfig.ROBOTAXI_API_BASE_URL_X).trim().trimEnd('/')
    private val SERVER_URL = "$BASE_URL/update_location"
    private val SUBMIT_ORDER_URL = "$BASE_URL/submit_order"
    private val LOG_URL = "$BASE_URL/log"
    private val FILTERS_URL = "$BASE_URL/a/f"
    private val TAGS_URL = "$BASE_URL/get_tags"
    private val REGISTER_DEVICE_URL = "$BASE_URL/register_device"
    private val CLIENT_CONFIG_URL = "$BASE_URL/client_config"
    private val NOTIFICATION_RESOLVE_URL = "$BASE_URL/notification/resolve"
    private val LOCAL_GEOCODE_URL = "$BASE_URL/api/geocode"
    private val CACHE_GEOCODE_URL = "$BASE_URL/api/cache_geocode"
    private val RUNTIME_ORDER_STATES_URL = "$BASE_URL/runtime/order_states"

    val orders = mutableStateListOf<CapturedOrder>()
    val runtimeOrderStates = mutableStateMapOf<String, RuntimeOrderState>()
    val nearbyEtaMinutesByOrderId = mutableStateMapOf<String, Int>()
    val failedParsings = mutableStateListOf<String>() 
    val taggedMentionMessages = mutableStateListOf<TaggedMentionMessage>()
    
    var isMonitoringActive by mutableStateOf(true) 
    var nearbyFilterStatus by mutableStateOf("附近：尚未計算 ETA")
    var lastProcessedOrderId: String = "" 
    var isDebugMode by mutableStateOf(false)
    var isHomecomingMode by mutableStateOf(false)
    var homecomingKeywords by mutableStateOf("")
    var orderDisplayMode by mutableStateOf(OrderDisplayMode.A)
    var uiDisplaySize by mutableStateOf(UiDisplaySize.STANDARD)
    var nearbyShowsReservationOrders by mutableStateOf(true)

    private const val LEGACY_DEFAULT_USER_TAG = "@劉大成TM(Johnny)"

    var userTag by mutableStateOf("")

    val groupMappings = mutableStateListOf<Pair<String, String>>()
    val allowedDispatchers = mutableStateListOf<String>()
    val notificationGroupCandidates = mutableStateListOf<String>()
    val notificationDispatcherCandidates = mutableStateListOf<Pair<String, String>>()
    val ignoredNotificationGroupCandidates = mutableStateListOf<String>()
    val ignoredNotificationDispatcherCandidates = mutableStateListOf<Pair<String, String>>()
    
    var activeGroupName: String = ""
    var activeDispatcher: String = "" 
    var activeRoadName: String = ""
    var activeEta: String = ""
    var isApiReady: Boolean = false
    var activeHoldForReview: Boolean = false
    var activeMentionOnly: Boolean = false
    var activeMentionVerified: Boolean = false
    private var activeEtaOrderId: String = ""
    private var activeEtaFallback: String = ""
    private var activeEtaSource: String = ""
    private val attemptRecords = linkedMapOf<String, AttemptRecord>()
    private val nearbyEtaRequestedAtByOrderId = mutableMapOf<String, Long>()
    private val fatGeocodeRequestedAtByOrderId = mutableMapOf<String, Long>()
    private val homecomingGeocodeRequestedAtByOrderId = mutableMapOf<String, Long>()
    private var nearbyLastOriginLat: Double? = null
    private var nearbyLastOriginLng: Double? = null
    private var nearbyLastRefreshAtMs: Long = 0L

    const val ETA_DECISION_TIMEOUT_MS = 5_000L
    const val D1 = 14.0
    private const val D2 = 15.0
    const val T1 = 15
    const val T2 = 20
    private const val NEARBY_REFRESH_INTERVAL_MS = 60_000L
    private const val NEARBY_REFRESH_MOVE_KM = 0.5
    private const val CLAIM_PICKUP_COLLISION_WINDOW_MS = 20 * 60_000L

    var authCode by mutableStateOf("")
    var deviceUid by mutableStateOf("")
    var googleMapsApiKey by mutableStateOf("")
    private var serverMapsApiKey by mutableStateOf("")
    var serverMapsApiKeySource by mutableStateOf("")
        private set
    var clientRole by mutableStateOf("")
        private set
    var clientDisplayName by mutableStateOf("")
        private set
    var clientExpiresAt by mutableStateOf("")
        private set
    var isClientIdentityReady by mutableStateOf(false)
    var serverAutomationEnabled by mutableStateOf(false)
        private set
    var serverObserveOnly by mutableStateOf(true)
        private set
    private var serverPremiumEnabled by mutableStateOf(false)
    private var appPackageName: String = ""
    private var appCertSha256: String = ""
    private var appIntegrityStatus: String = "UNKNOWN"
    private var serverSecurityPolicyVersion: Int = 0
    private var serverAppIntegrityEnforced: Boolean = false
    var hasAcceptedPilotConsent by mutableStateOf(false)
    var pilotConsentAcceptedAt by mutableStateOf("")
    var currentTrackingMode by mutableStateOf(TrackingMode.STATIONARY)
    private var lastClientConfigSuccessAt by mutableStateOf(0L)
    var clientConfigStatusText by mutableStateOf(S_AUTH_NOT_REFRESHED)
    @Volatile private var lastClientConfigRequestAt = 0L
    @Volatile private var clientConfigRequestInFlight = false
    @Volatile private var lastRuntimeStateRequestAt = 0L
    @Volatile private var runtimeStateRequestInFlight = false

    private const val CLIENT_CONFIG_REFRESH_INTERVAL_MS = 30_000L
    private const val CLIENT_CONFIG_PERMISSION_TTL_MS = 600_000L
    private const val RUNTIME_STATE_REFRESH_INTERVAL_MS = 15_000L
    private const val S_AUTH_NOT_REFRESHED = "A00"
    private const val S_AUTH_API_BASE_URL_MISSING = "A01"
    private const val S_AUTH_RELEASE_PRIVATE_BACKEND_BLOCKED = "A02"
    private const val S_AUTH_OK_AUTO = "A03"
    private const val S_AUTH_OK_DISABLED = "A04"
    private const val S_AUTH_OK_OBSERVE_ONLY = "A05"
    private const val S_AUTH_OK = "A06"
    private const val S_AUTH_LOCAL_ID_NOT_READY = "A07"
    private const val S_AUTH_REFRESHING = "A08"
    private const val S_AUTH_FAIL_NETWORK = "A09"
    private const val S_AUTH_DENIED_HTTP = "A10"
    private const val S_AUTH_FAIL_HTTP = "A11"
    private const val S_AUTH_LOCAL_ID_INVALID = "A12"
    private val RUNTIME_INVALID_ORDER_STATES = setOf(
        "EXPIRED",
        "DISAPPEARED",
        "ASSIGNED_OR_UNAVAILABLE"
    )

    // 新增：動態 Unicode 過濾正則
    var dynamicNoiseRegex by mutableStateOf<Regex?>(null)
    
    // 新增：動態解析標籤 (Emoji 等)
    val dynamicPickupTags = mutableListOf<String>()
    val dynamicDestTags = mutableListOf<String>()

    private fun getCurrentTimestamp(): String {
        return SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault()).format(Date())
    }

    fun appVersionLabel(): String {
        return "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE}) ${BuildConfig.BUILD_TYPE}"
    }

    fun uiFontDeltaSp(): Int {
        return when (uiDisplaySize) {
            UiDisplaySize.COMPACT -> -2
            UiDisplaySize.STANDARD -> 0
            UiDisplaySize.LARGE -> 2
        }
    }

    fun tokenTypeLabel(): String {
        return when (clientRole.trim().lowercase(Locale.ROOT)) {
            "developer", "admin" -> "開發者"
            "driver" -> "司機"
            "test" -> "測試"
            "" -> "未取得"
            else -> clientRole
        }
    }

    fun tokenExpiryLabel(): String {
        val expiry = clientExpiresAt.trim()
        return if (expiry.isBlank() || expiry.equals("null", ignoreCase = true)) "無到期日" else expiry
    }

    fun authSummaryText(): String {
        val permission = if (isAutomaticSendingAllowed()) "允許" else automationHoldReason()
        if (!BuildConfig.DEBUG) {
            return if (isAutomaticSendingAllowed()) "後台：已授權" else "後台：未授權"
        }
        return "後台：$permission / ${authStatusDebugLabel(clientConfigStatusText)}"
    }

    private fun authStatusDebugLabel(status: String): String {
        if (!BuildConfig.DEBUG) return ""
        val code = status.substringBefore(":")
        val suffix = status.substringAfter(":", "")
        val label = when (code) {
            S_AUTH_NOT_REFRESHED -> "AUTH_NOT_REFRESHED"
            S_AUTH_API_BASE_URL_MISSING -> "AUTH_API_BASE_URL_MISSING"
            S_AUTH_RELEASE_PRIVATE_BACKEND_BLOCKED -> "AUTH_RELEASE_PRIVATE_BACKEND_BLOCKED"
            S_AUTH_OK_AUTO -> listOf("AUTH", "OK", "AUTO").joinToString("_")
            S_AUTH_OK_DISABLED -> "AUTH_OK_DISABLED"
            S_AUTH_OK_OBSERVE_ONLY -> "AUTH_OK_OBSERVE_ONLY"
            S_AUTH_OK -> "AUTH_OK"
            S_AUTH_LOCAL_ID_NOT_READY -> "AUTH_LOCAL_ID_NOT_READY"
            S_AUTH_REFRESHING -> "AUTH_REFRESHING"
            S_AUTH_FAIL_NETWORK -> "AUTH_FAIL_NETWORK"
            S_AUTH_DENIED_HTTP -> "AUTH_DENIED_HTTP"
            S_AUTH_FAIL_HTTP -> "AUTH_FAIL_HTTP"
            S_AUTH_LOCAL_ID_INVALID -> "AUTH_LOCAL_ID_INVALID"
            else -> code
        }
        return if (suffix.isBlank()) label else "$label:$suffix"
    }

    fun updateGoogleMapsApiKey(context: Context, value: String) {
        googleMapsApiKey = sanitizeGoogleMapsApiKey(value)
        saveSettings(context)
    }

    fun isPremiumFeatureEnabled(): Boolean {
        return serverPremiumEnabled ||
            clientRole.trim().lowercase(Locale.ROOT) in setOf("developer", "admin")
    }

    fun setOrderDisplayMode(context: Context, mode: OrderDisplayMode) {
        if ((mode == OrderDisplayMode.N || mode == OrderDisplayMode.F) && !isPremiumFeatureEnabled()) {
            return
        }
        orderDisplayMode = mode
        isHomecomingMode = mode == OrderDisplayMode.H
        saveSettings(context)
    }

    private fun sanitizeAuthCode(input: String): String {
        return input.uppercase(Locale.ROOT).filter { it in 'A'..'Z' || it in '0'..'9' }.take(32)
    }

    private fun sanitizeGoogleMapsApiKey(input: String): String {
        return input.trim()
            .filter { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '_' || it == '-' }
            .take(128)
    }

    private fun sanitizeDeviceUid(input: String): String {
        return input.filter { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' }.take(128)
    }

    private fun effectiveGoogleMapsApiKey(): String {
        val localKey = googleMapsApiKey.trim()
        if (localKey.isNotEmpty()) return localKey
        val serverKey = serverMapsApiKey.trim()
        return serverKey
    }

    fun buildEtaDestination(order: CapturedOrder): String {
        if (order.pickupNavigationTarget.isNotBlank()) return order.pickupNavigationTarget

        val lat = order.lat
        val lng = order.lng
        if (lat != null && lng != null && lat != 0.0 && lng != 0.0) {
            return "$lat,$lng"
        }

        return normalizeEtaAddress(order.roadName)
    }

    fun hasReliablePickupTarget(order: CapturedOrder): Boolean {
        val lat = order.lat
        val lng = order.lng
        return order.pickupNavigationTarget.isNotBlank() ||
            (lat != null && lng != null && lat != 0.0 && lng != 0.0) ||
            hasReliablePickupTextTarget(order.roadName)
    }

    fun shouldHoldForPickupEtaReview(order: CapturedOrder, isParsed: Boolean): Boolean {
        return false
    }

    internal fun hasReliablePickupTextTarget(raw: String): Boolean {
        val text = normalizeEtaAddress(raw).replace("\\s+".toRegex(), "")
        if (text.isBlank()) return false
        if (text.contains("無指定") || text.contains("未指定") || text.contains("地址解析中")) return false

        val hasRoadToken = Regex("(路|街|大道|巷|弄|段)").containsMatchIn(text)
        val hasHouseNumber = Regex("\\d+(?:之\\d+)?號").containsMatchIn(text)
        val hasReadableRoadToken = Regex("(路|街|大道|段|巷|弄)").containsMatchIn(text)
        val hasStreetPoiToken = Regex(
            "(麥當勞|肯德基|摩斯|星巴克|小吃|餐廳|飯店|酒店|夜店|酒吧|KTV|火鍋|燒肉|咖啡|茶|店|門市|分店|影城|百貨|商場|市場|夜市|醫院|診所|學校|大學|車站|捷運)"
        ).containsMatchIn(text)
        return (hasRoadToken && hasHouseNumber && text.length >= 6) ||
            (hasReadableRoadToken && hasStreetPoiToken && text.length >= 5)
    }

    internal fun normalizeEtaAddress(raw: String): String {
        var text = raw.trim()
        if (text.isBlank()) return text

        text = text
            .replace(Regex("^上(?=(?:台北|臺北|新北|桃園|基隆)(?:市|縣|區))"), "")
            .replace("１", "1")
            .replace("２", "2")
            .replace("３", "3")
            .replace("４", "4")
            .replace("５", "5")
            .replace("６", "6")
            .replace("７", "7")
            .replace("８", "8")
            .replace("９", "9")
            .replace(Regex("([一二三四五六七八九十\\d])\\s*段")) { match ->
                "${normalizeChineseSectionNumber(match.groupValues[1])}段"
            }
            .replace(Regex("(\\d+)\\s*[-－]\\s*(\\d+)(?!號)"), "$1之$2")

        if (!text.endsWith("號") && Regex("\\d+(?:之\\d+)?$").containsMatchIn(text)) {
            text += "號"
        }

        if (!hasAdminArea(text)) {
            val compact = text.replace("\\s+".toRegex(), "")
            if (compact.startsWith("新生北路一段") ||
                compact.startsWith("新生北路二段") ||
                compact.startsWith("新生北路三段")
            ) {
                text = "台北市中山區$text"
            }
        }

        return text
    }

    private fun attemptIdFor(orderId: String): String {
        val positiveHash = orderId.hashCode().toLong().let { if (it < 0L) -it else it }
        return "ATT_$positiveHash"
    }

    private fun getOrCreateAttemptRecord(
        orderId: String,
        receivedAt: Long = 0L,
        groupName: String = ""
    ): AttemptRecord {
        val record = attemptRecords.getOrPut(orderId) {
            AttemptRecord(
                attemptId = attemptIdFor(orderId),
                orderId = orderId
            )
        }
        if (receivedAt > 0L && record.receivedAt == 0L) record.receivedAt = receivedAt
        if (groupName.isNotBlank() && record.groupName.isBlank()) record.groupName = groupName
        while (attemptRecords.size > 240) {
            val oldestKey = attemptRecords.keys.firstOrNull() ?: break
            attemptRecords.remove(oldestKey)
        }
        return record
    }

    private fun buildAttemptRecordLog(event: String, record: AttemptRecord): String {
        val notificationToGrid = if (record.receivedAt > 0L && record.gridShownAt > 0L) {
            record.gridShownAt - record.receivedAt
        } else {
            -1L
        }
        val notificationToClick = if (record.receivedAt > 0L && record.userClickedAt > 0L) {
            record.userClickedAt - record.receivedAt
        } else {
            -1L
        }
        val gridToClick = if (record.gridShownAt > 0L && record.userClickedAt > 0L) {
            record.userClickedAt - record.gridShownAt
        } else {
            -1L
        }
        val clickToEta = if (record.userClickedAt > 0L && record.etaReadyAt > 0L) {
            record.etaReadyAt - record.userClickedAt
        } else {
            -1L
        }
        return listOf(
            "event=$event",
            "attempt_id=${record.attemptId}",
            "order_id=${record.orderId.take(120)}",
            "received_at_ms=${record.receivedAt}",
            "grid_shown_at_ms=${record.gridShownAt}",
            "user_clicked_at_ms=${record.userClickedAt}",
            "eta_ready_at_ms=${record.etaReadyAt}",
            "notification_to_grid_ms=$notificationToGrid",
            "notification_to_click_ms=$notificationToClick",
            "grid_to_click_ms=$gridToClick",
            "click_to_eta_ready_ms=$clickToEta",
            "send_result=${record.sendResult}",
            "hold_reason=${record.holdReason}",
            "fallback=${record.fallback.take(20)}",
            "eta_source=${record.etaSource}",
            "group=${record.groupName.take(80)}"
        ).joinToString("; ")
    }

    private fun emitAttemptRecord(event: String, record: AttemptRecord) {
        sendLogToServer(WireLog.ATTEMPT_RECORD, buildAttemptRecordLog(event, record))
    }

    fun recordGridShown(order: CapturedOrder, gridShownAt: Long = System.currentTimeMillis()) {
        val record = synchronized(this) {
            getOrCreateAttemptRecord(order.id, order.timestamp, order.groupName).also {
                it.gridShownAt = gridShownAt
            }
        }
        emitAttemptRecord("grid_shown", record)
    }

    fun recordUserClicked(order: CapturedOrder, fallback: String, holdReason: String) {
        val record = synchronized(this) {
            getOrCreateAttemptRecord(order.id, order.timestamp, order.groupName).also {
                it.userClickedAt = System.currentTimeMillis()
                it.fallback = fallback
                if (holdReason.isNotBlank() && holdReason != "none") it.holdReason = holdReason
            }
        }
        emitAttemptRecord("user_clicked", record)
    }

    fun buildClaimPayloadBase(order: CapturedOrder): String {
        val pickup = claimPickupKeywordForOrder(order)
        if (pickup.isBlank()) return order.roadName.trim().take(32)

        val needsDropoff = hasSameGroupPickupKeywordCollision(order, pickup)
        if (!needsDropoff) return pickup.take(32)

        val dropoff = claimDropoffKeyword(order.destination)
            .ifBlank { claimDropoffKeyword(order.fullContent) }
        return listOf(pickup, dropoff)
            .filter { it.isNotBlank() }
            .joinToString("")
            .take(32)
    }

    fun shouldRequestEtaForClaim(order: CapturedOrder, selectedReply: String): Boolean {
        if (order.isTagMessage || order.isLikelyTruncated) return false
        if (!hasReliablePickupTarget(order)) return false
        return true
    }

    fun decideClaimEtaText(
        order: CapturedOrder,
        selectedFallback: String,
        etaMinutes: Int,
        nowMillis: Long = System.currentTimeMillis()
    ): String {
        val fallback = selectedFallback.trim().ifBlank { READY_REPLY_TEXT }
        if (etaMinutes < 0) return fallback

        val reservationAt = if (isReservationOrder(order)) {
            extractReservationAtMillis(order, nowMillis)
        } else {
            null
        }
        if (reservationAt != null) {
            val arrivalAt = nowMillis + etaMinutes * 60_000L
            val lateMs = arrivalAt - reservationAt
            return when {
                lateMs <= 0L -> READY_REPLY_TEXT
                lateMs <= 5 * 60_000L -> LATE_5_REPLY_TEXT
                lateMs <= 10 * 60_000L -> LATE_10_REPLY_TEXT
                else -> etaMinutesToReplyText(etaMinutes)
            }
        }

        return etaMinutesToReplyText(etaMinutes)
    }

    internal fun claimPickupKeyword(raw: String): String {
        val text = cleanClaimKeywordSource(raw)
        return extractRoadKeyword(text)
            ?: extractLandmarkKeyword(text)
            ?: ""
    }

    internal fun claimDropoffKeyword(raw: String): String {
        val text = cleanClaimKeywordSource(raw)
        return extractDistrictKeyword(text)
            ?: extractRoadKeyword(text)
            ?: extractLandmarkKeyword(text)
            ?: ""
    }

    private fun claimPickupKeywordForOrder(order: CapturedOrder): String {
        return claimPickupKeyword(order.roadName)
            .ifBlank { claimPickupKeyword(order.fullContent) }
    }

    private fun hasSameGroupPickupKeywordCollision(order: CapturedOrder, pickupKeyword: String): Boolean {
        if (pickupKeyword.isBlank()) return false
        val referenceAt = if (order.timestamp > 0L) order.timestamp else System.currentTimeMillis()
        return orders.toList().any { candidate ->
            if (candidate.id == order.id) return@any false
            if (candidate.groupName != order.groupName) return@any false
            if (!isWithinClaimCollisionWindow(candidate.timestamp, referenceAt)) return@any false
            claimPickupKeywordForOrder(candidate) == pickupKeyword
        }
    }

    private fun isWithinClaimCollisionWindow(candidateAt: Long, referenceAt: Long): Boolean {
        if (candidateAt <= 0L || referenceAt <= 0L) return false
        val delta = if (candidateAt >= referenceAt) {
            candidateAt - referenceAt
        } else {
            referenceAt - candidateAt
        }
        return delta <= CLAIM_PICKUP_COLLISION_WINDOW_MS
    }

    private fun etaMinutesToReplyText(etaMinutes: Int): String {
        return if (etaMinutes <= 0) READY_REPLY_TEXT else etaMinutes.toString()
    }

    private fun cleanClaimKeywordSource(raw: String): String {
        return raw
            .replace(Regex("\\[[PD]_TAG\\]"), " ")
            .replace(Regex("(上車地點|下車地點|上車|下車|目地|目的地|地址|時間|人數|備註|備注|Line名字|LINE名字)[：:：●\\s]*"), " ")
            .replace(Regex("[^\\p{IsHan}A-Za-z0-9/\\-一二三四五六七八九十段路街大道巷弄號區市鎮鄉站港園院店社區大樓中心]"), " ")
            .replace(Regex("\\s+"), "")
    }

    private fun extractDistrictKeyword(text: String): String? {
        val districtSuffix = text.indexOfAny(charArrayOf('區', '鎮', '鄉'))
        if (districtSuffix >= 0) {
            val beforeSuffix = text.substring(0, districtSuffix)
            val cityBoundary = maxOf(beforeSuffix.lastIndexOf('市'), beforeSuffix.lastIndexOf('縣'))
            val candidate = beforeSuffix.substring(cityBoundary + 1).takeLast(4)
            if (countHanChars(candidate) >= 2) return firstHanChars(candidate, 2)
        }
        val city = Regex("([\\p{IsHan}]{2,4}市)").find(text)?.groupValues?.getOrNull(1)
        return city
            ?.removeSuffix("市")
            ?.let { firstHanChars(it, 2) }
            ?.takeIf { !isGenericDistrictPrefix("${it}市") && countHanChars(it) >= 2 }
    }

    private fun extractRoadKeyword(text: String): String? {
        val roadText = text
            .replace(Regex("^\\d{3,5}"), "")
            .replace(Regex("^[\\p{IsHan}]{2,4}[市縣][\\p{IsHan}]{2,4}[區鎮鄉]"), "")
            .replace(Regex("^[\\p{IsHan}]{2,4}[區鎮鄉]"), "")
        val road = Regex("([\\p{IsHan}]{2,8}(?:大道|路|街)(?:[一二三四五六七八九十0-9]+段)?)")
            .find(roadText)
            ?.groupValues
            ?.getOrNull(1)
        return road
            ?.takeIf { countHanChars(it) >= 2 }
            ?.let { compactRoadKeyword(it) }
    }

    private fun extractLandmarkKeyword(text: String): String? {
        val upper = text.uppercase()
        listOf("ATT", "SOGO", "KTV").firstOrNull { upper.contains(it) }?.let { return it }
        listOf("車站", "高鐵", "機場").firstOrNull { text.contains(it) }?.let { return it }
        return Regex("[\\p{IsHan}]{2,12}")
            .findAll(text)
            .map { it.value }
            .firstOrNull { candidate ->
                countHanChars(candidate) >= 2 &&
                    candidate !in setOf("上車", "下車", "目地", "目的", "時間", "人數", "備註", "備注", "現在", "今天", "預約")
            }
            ?.let { firstHanChars(it, 2) }
    }

    private fun compactRoadKeyword(raw: String): String {
        val stem = raw
            .replace(Regex("(大道|路|街).*$"), "")
            .filter { Character.UnicodeScript.of(it.code) == Character.UnicodeScript.HAN }
        if (stem.length < 2) return stem
        return stem.take(2)
    }

    private fun firstHanChars(raw: String, count: Int): String {
        return raw
            .filter { Character.UnicodeScript.of(it.code) == Character.UnicodeScript.HAN }
            .take(count)
    }

    private fun isGenericDistrictPrefix(value: String): Boolean {
        return value in setOf("台北市", "臺北市", "新北市", "桃園市", "基隆市", "台中市", "臺中市", "台南市", "臺南市", "高雄市")
    }

    private fun countHanChars(value: String): Int {
        return value.count { Character.UnicodeScript.of(it.code) == Character.UnicodeScript.HAN }
    }

    fun recordAutomationTiming(
        orderId: String,
        stage: String,
        detail: String = "",
        occurredAt: Long = System.currentTimeMillis()
    ) {
        val message = synchronized(this) {
            val record = getOrCreateAttemptRecord(orderId)
            val clickToStage = if (record.userClickedAt > 0L) occurredAt - record.userClickedAt else -1L
            val gridToStage = if (record.gridShownAt > 0L) occurredAt - record.gridShownAt else -1L
            listOf(
                "attempt_id=${record.attemptId}",
                "order_id=${record.orderId.take(120)}",
                "stage=${stage.take(80)}",
                "occurred_at_ms=$occurredAt",
                "click_to_stage_ms=$clickToStage",
                "grid_to_stage_ms=$gridToStage",
                "group=${record.groupName.take(80)}",
                "detail=${detail.replace("\n", " ").replace("\r", " ").take(180)}"
            ).joinToString("; ")
        }
        sendLogToServer(WireLog.AUTOMATION_TIMING, message)
    }

    fun recordAttemptSendResult(orderId: String, sendResult: String, holdReason: String = "") {
        val record = synchronized(this) {
            getOrCreateAttemptRecord(orderId).also {
                it.sendResult = sendResult
                if (holdReason.isNotBlank() && holdReason != "none") it.holdReason = holdReason
            }
        }
        emitAttemptRecord("final_action", record)
    }

    @Synchronized
    fun beginEtaDecision(orderId: String, fallback: String, readyImmediately: Boolean) {
        activeEtaOrderId = orderId
        activeEtaFallback = fallback
        activeEta = fallback
        isApiReady = readyImmediately
        activeEtaSource = if (readyImmediately) "fixed" else "pending"
        val record = getOrCreateAttemptRecord(orderId).also {
            it.fallback = fallback
            it.etaSource = activeEtaSource
            if (readyImmediately) it.etaReadyAt = System.currentTimeMillis()
        }
        if (readyImmediately) emitAttemptRecord("eta_ready", record)
    }

    @Synchronized
    fun isEtaDecisionReady(orderId: String): Boolean {
        return activeEtaOrderId == orderId && isApiReady
    }

    @Synchronized
    fun etaTextForOrder(orderId: String): String? {
        return activeEta.takeIf { activeEtaOrderId == orderId && isApiReady }
    }

    @Synchronized
    fun etaSourceForOrder(orderId: String): String {
        return activeEtaSource.takeIf { activeEtaOrderId == orderId }.orEmpty()
    }

    fun completeEtaSuccess(orderId: String, etaText: String): Boolean {
        val accepted = synchronized(this) {
            if (activeEtaOrderId != orderId || isApiReady) return@synchronized false
            activeEta = etaText
            isApiReady = true
            activeEtaSource = "api"
            true
        }
        if (accepted) {
            val record = synchronized(this) {
                getOrCreateAttemptRecord(orderId).also {
                    it.etaReadyAt = System.currentTimeMillis()
                    it.etaSource = "api"
                }
            }
            emitAttemptRecord("eta_ready", record)
            sendLogToServer(WireLog.ETA_DECISION, "order_id=${orderId.take(80)}; source=api; result=$etaText")
        }
        return accepted
    }

    fun completeEtaFailure(orderId: String, reason: String): Boolean {
        var fallback = ""
        val accepted = synchronized(this) {
            if (activeEtaOrderId != orderId || isApiReady) return@synchronized false
            fallback = activeEtaFallback
            activeEta = fallback
            isApiReady = true
            activeEtaSource = "fallback"
            true
        }
        if (accepted) {
            val record = synchronized(this) {
                getOrCreateAttemptRecord(orderId).also {
                    it.etaReadyAt = System.currentTimeMillis()
                    it.etaSource = "fallback"
                    it.fallback = fallback
                    if (reason.isNotBlank()) it.holdReason = it.holdReason.ifBlank { reason.take(100) }
                }
            }
            emitAttemptRecord("eta_ready", record)
            sendLogToServer(
                WireLog.ETA_DECISION,
                "order_id=${orderId.take(80)}; source=fallback; fallback=$fallback; reason=${reason.take(100)}"
            )
        }
        return accepted
    }

    private fun normalizeChineseSectionNumber(value: String): String {
        return when (value) {
            "1" -> "一"
            "2" -> "二"
            "3" -> "三"
            "4" -> "四"
            "5" -> "五"
            "6" -> "六"
            "7" -> "七"
            "8" -> "八"
            "9" -> "九"
            else -> value
        }
    }

    private fun hasAdminArea(text: String): Boolean {
        return text.contains("市") || text.contains("縣") || text.contains("區") || text.contains("鄉") || text.contains("鎮")
    }

    private fun ensureDeviceUid(context: Context): String {
        if (deviceUid.isNotBlank()) {
            deviceUid = sanitizeDeviceUid(deviceUid)
            if (deviceUid.isNotBlank()) return deviceUid
        }
        val androidId = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID)
        deviceUid = sanitizeDeviceUid(androidId ?: "").takeIf { it.isNotBlank() }
            ?: UUID.randomUUID().toString().replace("-", "")
        return deviceUid
    }

    private fun refreshClientIntegrity(context: Context) {
        val snapshot = SecurityPolicy.snapshot(context)
        appPackageName = snapshot.packageName
        appCertSha256 = snapshot.certSha256
        appIntegrityStatus = snapshot.status
        if (BuildConfig.BUILD_TYPE == "release" && snapshot.status != "OK") {
            Log.w("AUTH_LOG", "client integrity warning: ${snapshot.status}")
        }
    }

    fun bindDeviceIdentity(context: Context) {
        authCode = sanitizeAuthCode(authCode)
        googleMapsApiKey = sanitizeGoogleMapsApiKey(googleMapsApiKey)
        ensureDeviceUid(context)
        refreshClientIntegrity(context)
        isClientIdentityReady = authCode.trim().matches(Regex("[A-Z0-9]{4,32}")) &&
            deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))
        registerDevice()
        saveSettings(context)
    }

    fun bindDeviceIdentityBlocking(context: Context): Pair<Boolean, String> {
        authCode = sanitizeAuthCode(authCode)
        googleMapsApiKey = sanitizeGoogleMapsApiKey(googleMapsApiKey)
        ensureDeviceUid(context)
        refreshClientIntegrity(context)

        val tokenValid = authCode.trim().matches(Regex("[A-Z0-9]{4,32}"))
        val uidValid = deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))
        isClientIdentityReady = false
        if (!tokenValid) return false to "Token 格式不正確"
        if (!uidValid) return false to "手機 UID 格式不正確"
        if (!isBackendEndpointAllowed()) return false to "後端入口未設定或不可用: $clientConfigStatusText"

        val json = JSONObject().apply {
            addClientIdentity(this)
            addAppMetadata(this)
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())

        return try {
            val response = client.newCall(authedRequestBuilder(REGISTER_DEVICE_URL, "POST", bodyText).post(body).build()).execute()
            response.use {
                val responseBody = it.body?.string() ?: ""
                if (!it.isSuccessful) {
                    isClientIdentityReady = false
                    return false to "後端綁定失敗 HTTP ${it.code}: ${responseBody.take(120)}"
                }
                val status = JSONObject(responseBody).optString("status", "")
                if (status != "success") {
                    isClientIdentityReady = false
                    return false to "後端綁定失敗: ${responseBody.take(120)}"
                }
                applyClientConfig(responseBody)
                isClientIdentityReady = true
                saveSettings(context)
                true to "裝置綁定成功"
            }
        } catch (e: Exception) {
            isClientIdentityReady = false
            false to "無法連線後端: ${e.message?.take(120).orEmpty()}"
        }
    }

    private fun addClientIdentity(json: JSONObject) {
        json.put("auth_code", authCode.trim())
        json.put("device_uid", deviceUid.trim())
    }

    private fun canUseServer(): Boolean {
        if (!isBackendEndpointAllowed()) return false
        return isClientIdentityReady &&
            authCode.matches(Regex("[A-Z0-9]{4,32}")) &&
            deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))
    }

    private fun isBackendEndpointAllowed(): Boolean {
        if (!BASE_URL.startsWith("https://") && !BASE_URL.startsWith("http://")) {
            clientConfigStatusText = S_AUTH_API_BASE_URL_MISSING
            return false
        }
        if (BuildConfig.BUILD_TYPE == "release" && BASE_URL.contains("://100.")) {
            clientConfigStatusText = S_AUTH_RELEASE_PRIVATE_BACKEND_BLOCKED
            return false
        }
        return true
    }

    private fun addAppMetadata(json: JSONObject) {
        json.put("app_version", BuildConfig.VERSION_NAME)
        json.put("app_version_code", BuildConfig.VERSION_CODE)
        json.put("app_build_type", BuildConfig.BUILD_TYPE)
        json.put("app_package", appPackageName)
        json.put("app_cert_sha256", appCertSha256)
        json.put("app_integrity_status", appIntegrityStatus)
    }

    private fun authedRequestBuilder(url: String, method: String = "GET", bodyText: String = ""): Request.Builder {
        val timestampMs = System.currentTimeMillis().toString()
        val nonce = UUID.randomUUID().toString().replace("-", "")
        val bodyHash = SecurityPolicy.sha256Hex(bodyText.toByteArray(Charsets.UTF_8))
        val signature = SecurityPolicy.requestSignature(
            authCode = authCode,
            deviceUid = deviceUid,
            appCertSha256 = appCertSha256,
            method = method,
            pathAndQuery = requestPathAndQuery(url),
            timestampMs = timestampMs,
            nonce = nonce,
            bodyHash = bodyHash
        )
        return Request.Builder()
            .url(url)
            .addHeader("X-Auth-Code", authCode.trim())
            .addHeader("X-Device-Uid", deviceUid.trim())
            .addHeader("X-App-Version", BuildConfig.VERSION_NAME)
            .addHeader("X-App-Version-Code", BuildConfig.VERSION_CODE.toString())
            .addHeader("X-App-Build-Type", BuildConfig.BUILD_TYPE)
            .addHeader("X-App-Package", appPackageName)
            .addHeader("X-App-Cert-Sha256", appCertSha256)
            .addHeader("X-App-Integrity-Status", appIntegrityStatus)
            .addHeader("X-Req-Ts", timestampMs)
            .addHeader("X-Req-Nonce", nonce)
            .addHeader("X-Req-Body-Sha256", bodyHash)
            .addHeader("X-Req-Signature", signature)
    }

    private fun requestPathAndQuery(url: String): String {
        return runCatching {
            val uri = URI(url)
            val path = uri.rawPath?.takeIf { it.isNotBlank() } ?: "/"
            val query = uri.rawQuery
            if (query.isNullOrBlank()) path else "$path?$query"
        }.getOrDefault("/")
    }

    fun registerDevice() {
        if (!isBackendEndpointAllowed()) return
        if (authCode.isBlank() || deviceUid.isBlank()) return
        if (!authCode.trim().matches(Regex("[A-Z0-9]{4,32}"))) return
        if (!deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))) return
        val json = JSONObject().apply {
            addClientIdentity(this)
            addAppMetadata(this)
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())
        client.newCall(authedRequestBuilder(REGISTER_DEVICE_URL, "POST", bodyText).post(body).build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.e("AUTH_LOG", "裝置綁定失敗: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    val body = it.body?.string() ?: ""
                    if (!it.isSuccessful) {
                        Log.e("AUTH_LOG", "裝置綁定被拒: HTTP ${it.code}")
                        return
                    }
                    applyClientConfig(body)
                }
            }
        })
    }

    private fun applyClientConfig(body: String) {
        if (body.isBlank()) return
        try {
            val json = JSONObject(body)
            if (json.optString("status") != "success") return
            val mapsKey = sanitizeGoogleMapsApiKey(json.optString("maps_api_key", ""))
            serverMapsApiKey = mapsKey
            serverMapsApiKeySource = json.optString("maps_api_key_source", "")
            clientRole = json.optString("role", clientRole)
            clientDisplayName = json.optString("display_name", clientDisplayName)
            clientExpiresAt = json.optString("expires_at", clientExpiresAt)
            serverAutomationEnabled = json.optBoolean("automation_enabled", false)
            serverObserveOnly = json.optBoolean("observe_only", true)
            serverPremiumEnabled = json.optBoolean("premium_enabled", false)
            serverSecurityPolicyVersion = json.optInt("security_policy_version", 0)
            serverAppIntegrityEnforced = json.optBoolean("app_integrity_enforced", false)
            clientConfigRequestInFlight = false
            lastClientConfigSuccessAt = System.currentTimeMillis()
            clientConfigStatusText = when {
                serverAutomationEnabled && !serverObserveOnly -> S_AUTH_OK_AUTO
                !serverAutomationEnabled -> S_AUTH_OK_DISABLED
                serverObserveOnly -> S_AUTH_OK_OBSERVE_ONLY
                else -> S_AUTH_OK
            }
            if (serverMapsApiKey.isNotBlank()) {
                Log.d("AUTH_LOG", "已載入後端 ETA API Key: $serverMapsApiKeySource")
            }
        } catch (e: Exception) {
            Log.e("AUTH_LOG", "解析後端設定失敗: ${e.message}")
        }
    }

    fun fetchClientConfig() {
        if (!canUseServer()) {
            clientConfigStatusText = S_AUTH_LOCAL_ID_NOT_READY
            return
        }
        if (clientConfigRequestInFlight) {
            clientConfigStatusText = S_AUTH_REFRESHING
            return
        }
        clientConfigRequestInFlight = true
        clientConfigStatusText = S_AUTH_REFRESHING
        lastClientConfigRequestAt = System.currentTimeMillis()
        client.newCall(authedRequestBuilder(CLIENT_CONFIG_URL).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                clientConfigRequestInFlight = false
                clientConfigStatusText = "$S_AUTH_FAIL_NETWORK:${e.message?.take(80).orEmpty()}"
                Log.e("AUTH_LOG", "後端設定讀取失敗: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                clientConfigRequestInFlight = false
                response.use {
                    if (!it.isSuccessful) {
                        if (it.code == 401 || it.code == 403) {
                            serverAutomationEnabled = false
                            serverObserveOnly = true
                            lastClientConfigSuccessAt = 0L
                            clientConfigStatusText = "$S_AUTH_DENIED_HTTP:${it.code}"
                        } else {
                            clientConfigStatusText = "$S_AUTH_FAIL_HTTP:${it.code}"
                        }
                        Log.e("AUTH_LOG", "後端設定被拒: HTTP ${it.code}")
                        return
                    }
                    applyClientConfig(it.body?.string() ?: "")
                }
            }
        })
    }

    fun forceRefreshClientConfig(context: Context) {
        authCode = sanitizeAuthCode(authCode)
        ensureDeviceUid(context)
        isClientIdentityReady = authCode.trim().matches(Regex("[A-Z0-9]{4,32}")) &&
            deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))
        saveSettings(context)
        if (!isClientIdentityReady) {
            clientConfigStatusText = S_AUTH_LOCAL_ID_INVALID
            return
        }
        clientConfigRequestInFlight = false
        fetchClientConfig()
    }

    fun refreshClientConfigIfStale() {
        if (!canUseServer()) return
        if (System.currentTimeMillis() - lastClientConfigRequestAt >= CLIENT_CONFIG_REFRESH_INTERVAL_MS) {
            fetchClientConfig()
        }
    }

    fun refreshRuntimeOrderStatesIfStale() {
        if (!canUseServer()) return
        if (runtimeStateRequestInFlight) return
        if (System.currentTimeMillis() - lastRuntimeStateRequestAt < RUNTIME_STATE_REFRESH_INTERVAL_MS) return
        fetchRuntimeOrderStates()
    }

    fun fetchRuntimeOrderStates(limit: Int = 300) {
        if (!canUseServer()) return
        if (runtimeStateRequestInFlight) return
        runtimeStateRequestInFlight = true
        lastRuntimeStateRequestAt = System.currentTimeMillis()
        val safeLimit = limit.coerceIn(1, 500)
        val url = "$RUNTIME_ORDER_STATES_URL?limit=$safeLimit&sweep=1"
        client.newCall(authedRequestBuilder(url).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                runtimeStateRequestInFlight = false
                Log.d("RUNTIME_STATE", "Runtime state refresh failed: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                runtimeStateRequestInFlight = false
                response.use {
                    if (!it.isSuccessful) {
                        Log.d("RUNTIME_STATE", "Runtime state refresh HTTP ${it.code}")
                        return
                    }
                    try {
                        val json = JSONObject(it.body?.string().orEmpty())
                        if (json.optString("status") != "success") return
                        val data = json.optJSONArray("data") ?: JSONArray()
                        if (runtimeOrderStates.size > 1000) runtimeOrderStates.clear()
                        for (i in 0 until data.length()) {
                            val item = data.optJSONObject(i) ?: continue
                            val orderId = item.optString("order_id").trim()
                            if (orderId.isBlank()) continue
                            val state = RuntimeOrderState(
                                orderId = orderId,
                                state = item.optString("state").trim(),
                                stateReason = item.optString("state_reason").trim(),
                                confidence = item.optDouble("confidence", 0.0),
                                lastUpdatedAtMs = item.optLong("last_updated_at_ms", 0L),
                                auditTimestampMs = item.optLong("audit_timestamp_ms", 0L)
                            )
                            runtimeOrderStates[orderId] = state
                            val appOrderId = item.optString("app_order_id").trim()
                            if (appOrderId.isNotBlank()) runtimeOrderStates[appOrderId] = state
                            val appOrderIds = item.optJSONArray("app_order_ids")
                            if (appOrderIds != null) {
                                for (j in 0 until appOrderIds.length()) {
                                    val linkedId = appOrderIds.optString(j).trim()
                                    if (linkedId.isNotBlank()) runtimeOrderStates[linkedId] = state
                                }
                            }
                        }
                        removeRuntimeInvalidatedOrders()
                    } catch (e: Exception) {
                        Log.e("RUNTIME_STATE", "Runtime state parse failed: ${e.message}")
                    }
                }
            }
        })
    }

    private fun removeRuntimeInvalidatedOrders() {
        if (orders.isEmpty()) return
        val processingOrderId = A2.currentProcessingOrderId
        val before = orders.size
        orders.removeAll { order ->
            if (order.id == processingOrderId && A2.isTaskPending) {
                return@removeAll false
            }
            val state = runtimeOrderStates[order.id]?.state ?: return@removeAll false
            state in RUNTIME_INVALID_ORDER_STATES
        }
        val removed = before - orders.size
        if (removed > 0) {
            Log.d("RUNTIME_STATE", "Removed $removed invalidated runtime orders from grid")
        }
    }

    fun isAutomaticSendingAllowed(): Boolean {
        val age = System.currentTimeMillis() - lastClientConfigSuccessAt
        if (isClientIdentityReady &&
            lastClientConfigSuccessAt > 0L &&
            age > CLIENT_CONFIG_REFRESH_INTERVAL_MS &&
            !clientConfigRequestInFlight
        ) {
            fetchClientConfig()
        }
        return isClientIdentityReady &&
            lastClientConfigSuccessAt > 0L &&
            age <= CLIENT_CONFIG_PERMISSION_TTL_MS &&
            serverAutomationEnabled &&
            !serverObserveOnly
    }

    fun automationHoldReason(): String {
        val age = System.currentTimeMillis() - lastClientConfigSuccessAt
        return when {
            !isClientIdentityReady -> "裝置尚未通過驗證"
            lastClientConfigSuccessAt == 0L || age > CLIENT_CONFIG_PERMISSION_TTL_MS -> "後台授權狀態待更新"
            !serverAutomationEnabled -> "後台已停用自動操作"
            serverObserveOnly -> "後台觀察模式"
            else -> ""
        }
    }

    private fun fetchClientConfigBlocking() {
        if (!canUseServer()) return
        try {
            val response = client.newCall(authedRequestBuilder(CLIENT_CONFIG_URL).get().build()).execute()
            response.use {
                if (it.isSuccessful) {
                    applyClientConfig(it.body?.string() ?: "")
                } else {
                    serverAutomationEnabled = false
                    serverObserveOnly = true
                    lastClientConfigSuccessAt = 0L
                    Log.e("AUTH_LOG", "後端設定同步讀取被拒: HTTP ${it.code}")
                }
            }
        } catch (e: Exception) {
            Log.e("AUTH_LOG", "後端設定同步讀取失敗: ${e.message}")
        }
    }

    fun fetchUnicodeFilters() {
        if (!canUseServer()) return
        client.newCall(authedRequestBuilder(FILTERS_URL).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.e("REPO_LOG", "獲取過濾規則失敗: ${e.message}")
            }
            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    if (!it.isSuccessful) return
                    val body = it.body?.string() ?: return
                    try {
                        val json = JSONObject(body)
                        if (json.getString("status") == "success") {
                            val data = json.getJSONArray("data")
                            val patterns = mutableListOf<String>()
                            for (i in 0 until data.length()) {
                                patterns.add(data.getString(i))
                            }
                            if (patterns.isNotEmpty()) {
                                val combinedPattern = patterns.joinToString("|")
                                dynamicNoiseRegex = combinedPattern.toRegex()
                                Log.d("REPO_LOG", "成功加載 ${patterns.size} 條過濾規則")
                            }
                        }
                    } catch (e: Exception) {
                        Log.e("REPO_LOG", "解析規則失敗: ${e.message}")
                    }
                }
            }
        })
    }

    fun fetchDynamicTags() {
        if (!canUseServer()) return
        client.newCall(authedRequestBuilder(TAGS_URL).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.e("REPO_LOG", "獲取動態標籤失敗: ${e.message}")
            }
            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    if (!it.isSuccessful) return
                    val body = it.body?.string() ?: return
                    try {
                        val json = JSONObject(body)
                        if (json.getString("status") == "success") {
                            val data = json.getJSONArray("data")
                            dynamicPickupTags.clear()
                            dynamicDestTags.clear()
                            for (i in 0 until data.length()) {
                                val obj = data.getJSONObject(i)
                                val pattern = obj.getString("pattern")
                                val type = obj.getString("tag_type")
                                if (type == "P") dynamicPickupTags.add(pattern)
                                else if (type == "D") dynamicDestTags.add(pattern)
                            }
                            Log.d("REPO_LOG", "成功加載 ${dynamicPickupTags.size} 個上車標籤, ${dynamicDestTags.size} 個下車標籤")
                        }
                    } catch (e: Exception) {
                        Log.e("REPO_LOG", "解析動態標籤失敗: ${e.message}")
                    }
                }
            }
        })
    }

    fun getCarCard(group: String): String {
        val currentGroup = group.trim()
        if (currentGroup.isBlank()) return ""
        return groupMappings.firstOrNull { item ->
            val groupKey = item.first.trim()
            groupKey.isNotBlank() &&
                (currentGroup.contains(groupKey, ignoreCase = true) ||
                    groupKey.contains(currentGroup, ignoreCase = true))
        }?.second?.trim().orEmpty()
    }

    fun isNoMentionGroup(group: String): Boolean {
        return NotificationIdentityResolver.isConfiguredMwNoMentionGroup(
            group,
            groupMappings.map { it.first }
        )
    }

    @Synchronized
    fun recordNotificationCandidate(groupName: String, dispatcher: String, includeDispatcher: Boolean = true): Boolean {
        var changed = false
        val cleanGroup = cleanNotificationCandidate(groupName, maxLength = 120)
        if (isUsableNotificationGroupCandidate(cleanGroup) &&
            !isIgnoredNotificationGroupCandidate(cleanGroup) &&
            groupMappings.none { NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) } &&
            notificationGroupCandidates.none { NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it) }
        ) {
            notificationGroupCandidates.add(0, cleanGroup)
            changed = true
            trimCandidateLists()
        }

        val cleanDispatcher = cleanNotificationCandidate(dispatcher, maxLength = 80)
        if (includeDispatcher &&
            cleanDispatcher.isNotBlank() &&
            cleanGroup.isNotBlank() &&
            !isIgnoredNotificationDispatcherCandidate(cleanGroup, cleanDispatcher) &&
            allowedDispatchers.none { matchesSimpleName(cleanDispatcher, it) } &&
            notificationDispatcherCandidates.none {
                NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) &&
                    matchesSimpleName(cleanDispatcher, it.second)
            }
        ) {
            notificationDispatcherCandidates.add(0, cleanGroup to cleanDispatcher)
            changed = true
            trimCandidateLists()
        }
        return changed
    }

    @Synchronized
    fun rejectNotificationGroupCandidate(context: Context, groupName: String) {
        val cleanGroup = cleanNotificationCandidate(groupName, maxLength = 120)
        if (isUsableNotificationGroupCandidate(cleanGroup) &&
            ignoredNotificationGroupCandidates.none { NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it) }
        ) {
            ignoredNotificationGroupCandidates.add(0, cleanGroup)
        }
        notificationGroupCandidates.removeAll { NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it) }
        notificationDispatcherCandidates.removeAll { NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) }
        trimCandidateLists()
        saveSettings(context)
    }

    @Synchronized
    fun rejectNotificationDispatcherCandidate(context: Context, groupName: String, dispatcher: String) {
        val cleanGroup = cleanNotificationCandidate(groupName, maxLength = 120)
        val cleanDispatcher = cleanNotificationCandidate(dispatcher, maxLength = 80)
        if (cleanGroup.isNotBlank() && cleanDispatcher.isNotBlank() &&
            ignoredNotificationDispatcherCandidates.none {
                NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) &&
                    matchesSimpleName(cleanDispatcher, it.second)
            }
        ) {
            ignoredNotificationDispatcherCandidates.add(0, cleanGroup to cleanDispatcher)
        }
        notificationDispatcherCandidates.removeAll {
            NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) &&
                matchesSimpleName(cleanDispatcher, it.second)
        }
        trimCandidateLists()
        saveSettings(context)
    }

    @Synchronized
    fun clearNotificationCandidates(context: Context) {
        notificationGroupCandidates.clear()
        notificationDispatcherCandidates.clear()
        saveSettings(context)
    }

    private fun trimCandidateLists() {
        while (notificationGroupCandidates.size > 80) {
            notificationGroupCandidates.removeAt(notificationGroupCandidates.size - 1)
        }
        while (notificationDispatcherCandidates.size > 120) {
            notificationDispatcherCandidates.removeAt(notificationDispatcherCandidates.size - 1)
        }
        while (ignoredNotificationGroupCandidates.size > 160) {
            ignoredNotificationGroupCandidates.removeAt(ignoredNotificationGroupCandidates.size - 1)
        }
        while (ignoredNotificationDispatcherCandidates.size > 240) {
            ignoredNotificationDispatcherCandidates.removeAt(ignoredNotificationDispatcherCandidates.size - 1)
        }
    }

    private fun isIgnoredNotificationGroupCandidate(cleanGroup: String): Boolean {
        return ignoredNotificationGroupCandidates.any {
            NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it)
        }
    }

    private fun isIgnoredNotificationDispatcherCandidate(cleanGroup: String, cleanDispatcher: String): Boolean {
        return ignoredNotificationDispatcherCandidates.any {
            NotificationIdentityResolver.matchesConfiguredGroup(cleanGroup, it.first) &&
                matchesSimpleName(cleanDispatcher, it.second)
        }
    }

    private fun cleanNotificationCandidate(value: String, maxLength: Int): String {
        return value
            .replace("\n", " ")
            .replace("\r", " ")
            .replace(Regex("\\s+"), " ")
            .trim()
            .take(maxLength)
    }

    private fun isUsableNotificationGroupCandidate(value: String): Boolean {
        if (value.length < 2) return false
        val normalized = value.replace(Regex("[^\\p{L}\\p{N}]"), "")
        if (normalized.length < 2) return false
        val upper = normalized.uppercase(Locale.ROOT)
        if (upper == "LINE" || upper == "LINEWORKS") return false
        if (value.contains("新訊息") || value.contains("則訊息")) return false
        return true
    }

    private fun matchesSimpleName(candidate: String, configured: String): Boolean {
        val a = candidate.trim()
        val b = configured.trim()
        if (a.isBlank() || b.isBlank()) return false
        if (a.equals(b, ignoreCase = true)) return true
        val na = a.replace(Regex("[^\\p{L}\\p{N}]"), "")
        val nb = b.replace(Regex("[^\\p{L}\\p{N}]"), "")
        if (na.length < 2 || nb.length < 2) return false
        return na.equals(nb, ignoreCase = true)
    }

    fun getEstimatedMinutes(lat: Double, lng: Double, dest: String): Int {
        if (lat == 0.0) {
            sendLogToServer(WireLog.ETA_FAIL, "origin_location_invalid")
            return -1
        }
        if (googleMapsApiKey.trim().isBlank() && serverMapsApiKey.isBlank()) {
            fetchClientConfigBlocking()
        }
        val mapsKey = effectiveGoogleMapsApiKey()
        if (mapsKey.isEmpty()) {
            sendLogToServer(WireLog.ETA_FAIL, WireLog.err(WireLog.E_MAPS_KEY_EMPTY))
            return -1
        }
        try {
            val encodedDest = URLEncoder.encode(dest, "UTF-8")
            val url = "https://maps.googleapis.com/maps/api/distancematrix/json?origins=$lat,$lng&destinations=$encodedDest&departure_time=now&traffic_model=best_guess&key=$mapsKey"
            val response = etaClient.newCall(Request.Builder().url(url).build()).execute()
            val jsonString = response.body?.string() ?: ""
            val json = JSONObject(jsonString)
            val apiStatus = json.optString("status", "")
            if (apiStatus == "OK") {
                val element = json.getJSONArray("rows").getJSONObject(0).getJSONArray("elements").getJSONObject(0)
                val elementStatus = element.optString("status", "")
                if (elementStatus == "OK") {
                    val duration = if (element.has("duration_in_traffic")) element.getJSONObject("duration_in_traffic").getInt("value") else element.getJSONObject("duration").getInt("value")
                    val resultMins = ((duration + 299) / 300) * 5
                    val originAddress = json.optJSONArray("origin_addresses")?.optString(0, "").orEmpty()
                    val destinationAddress = json.optJSONArray("destination_addresses")?.optString(0, "").orEmpty()
                    val distanceMeters = element.optJSONObject("distance")?.optInt("value", -1) ?: -1
                    diagnosticScope.launch {
                        val trace = traceEtaDestination(dest, mapsKey)
                        sendLogToServer(
                            WireLog.ETA_OK,
                            "origin=$lat,$lng; dest_query=${dest.take(100)}; " +
                                "dm_origin=${originAddress.take(140)}; dm_dest=${destinationAddress.take(140)}; " +
                                "geocode_status=${trace.status}; geocode_address=${trace.formattedAddress.take(140)}; " +
                                "geocode_lat=${trace.lat ?: ""}; geocode_lng=${trace.lng ?: ""}; " +
                                "place_id=${trace.placeId.take(80)}; distance_m=$distanceMeters; " +
                                "duration_sec=$duration; rounded_min=$resultMins; geocode_error=${trace.error.take(120)}"
                        )
                    }
                    return resultMins
                }
                sendLogToServer(WireLog.ETA_FAIL, "element_status=$elementStatus; dest=$dest")
                return -1
            }
            val errorMessage = json.optString("error_message", "").take(180)
            sendLogToServer(WireLog.ETA_FAIL, "api_status=$apiStatus; error=$errorMessage; dest=$dest")
            return -1
        } catch (e: Exception) {
            sendLogToServer(WireLog.ETA_FAIL, "exception=${e.javaClass.simpleName}: ${e.message?.take(180).orEmpty()}; dest=$dest")
            return -1
        }
    }

    private fun traceEtaDestination(dest: String, mapsKey: String): EtaGeocodeTrace {
        val coordinateMatch = Regex("^\\s*(-?\\d+(?:\\.\\d+)?)\\s*,\\s*(-?\\d+(?:\\.\\d+)?)\\s*$").find(dest)
        if (coordinateMatch != null) {
            return EtaGeocodeTrace(
                status = "LOCAL_COORDINATE",
                formattedAddress = "coordinate_destination",
                lat = coordinateMatch.groupValues[1].toDoubleOrNull(),
                lng = coordinateMatch.groupValues[2].toDoubleOrNull()
            )
        }

        return try {
            val encodedDest = URLEncoder.encode(dest, "UTF-8")
            val url = "https://maps.googleapis.com/maps/api/geocode/json?address=$encodedDest&language=zh-TW&key=$mapsKey"
            val response = client.newCall(Request.Builder().url(url).build()).execute()
            val body = response.body?.string().orEmpty()
            response.close()

            val json = JSONObject(body)
            val status = json.optString("status", "")
            if (status != "OK") {
                return EtaGeocodeTrace(
                    status = status.ifBlank { "UNKNOWN" },
                    error = json.optString("error_message", "")
                )
            }

            val first = json.getJSONArray("results").getJSONObject(0)
            val location = first.getJSONObject("geometry").getJSONObject("location")
            val resultLat = location.optDouble("lat")
            val resultLng = location.optDouble("lng")
            seedRemoteAddressCache(dest, resultLat, resultLng, "APP_ETA_GEOCODE")
            EtaGeocodeTrace(
                status = status,
                formattedAddress = first.optString("formatted_address", ""),
                lat = resultLat,
                lng = resultLng,
                placeId = first.optString("place_id", "")
            )
        } catch (e: Exception) {
            EtaGeocodeTrace(
                status = "EXCEPTION",
                error = "${e.javaClass.simpleName}: ${e.message.orEmpty()}"
            )
        }
    }

    private fun seedRemoteAddressCache(address: String, lat: Double, lng: Double, source: String) {
        if (!canUseServer() || address.isBlank() || !isTaiwanCoordinate(lat, lng)) return
        val json = JSONObject().apply {
            addClientIdentity(this)
            put("address", address)
            put("lat", lat)
            put("lng", lng)
            put("source", source)
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())
        client.newCall(authedRequestBuilder(CACHE_GEOCODE_URL, "POST", bodyText).post(body).build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.d("API_LOG", "Remote cache seed unavailable: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    if (it.isSuccessful) {
                        sendLogToServer(
                            WireLog.REMOTE_GEOCODE_CACHE_SEEDED,
                            "source=$source; address=${address.take(100)}; lat=$lat; lng=$lng"
                        )
                    }
                }
            }
        })
    }

    fun extractEmojiUnicodes(text: String): String {
        val result = StringBuilder()
        var i = 0
        while (i < text.length) {
            val codePoint = text.codePointAt(i)
            if (codePoint > 127) {
                val hex = Integer.toHexString(codePoint).uppercase()
                result.append("${Character.toChars(codePoint).concatToString()}(\\u$hex) ")
            }
            i += Character.charCount(codePoint)
        }
        return result.toString().trim()
    }

    fun sendLogToServer(tag: String, message: String) {
        Log.d("REPO_LOG", "[$tag] $message")
        if (!canUseServer()) return
        val json = JSONObject().apply {
            addClientIdentity(this)
            put("tag", tag)
            put("message", message)
        }
        val mediaType = "application/json".toMediaType()
        val bodyText = json.toString()
        val correctBody = bodyText.toRequestBody(mediaType)
        
        client.newCall(authedRequestBuilder(LOG_URL, "POST", bodyText).post(correctBody).build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {}
            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) { response.close() }
        })
    }

    fun resolveNotificationDecision(
        rawText: String,
        groupName: String,
        dispatcher: String,
        receivedAt: Long,
        ingestSequence: Long,
        callback: (BackendNotificationDecisionResult?) -> Unit
    ) {
        if (!canUseServer()) {
            callback(null)
            return
        }
        val json = JSONObject().apply {
            addClientIdentity(this)
            addAppMetadata(this)
            put("raw_text", rawText)
            put("group_name", groupName)
            put("dispatcher", dispatcher)
            put("received_at_ms", receivedAt)
            put("ingest_sequence", ingestSequence)
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())
        decisionClient.newCall(
            authedRequestBuilder(NOTIFICATION_RESOLVE_URL, "POST", bodyText).post(body).build()
        ).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.w("API_LOG", "notification resolve failed: ${e.message}")
                callback(null)
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    val bodyString = it.body?.string().orEmpty()
                    if (!it.isSuccessful) {
                        Log.w("API_LOG", "notification resolve HTTP ${it.code}: ${bodyString.take(120)}")
                        callback(null)
                        return
                    }
                    callback(parseBackendNotificationDecision(bodyString))
                }
            }
        })
    }

    private fun parseBackendNotificationDecision(body: String): BackendNotificationDecisionResult? {
        return try {
            val json = JSONObject(body)
            val ordersJson = json.optJSONArray("orders") ?: JSONArray()
            val orders = mutableListOf<BackendOrderDecision>()
            for (i in 0 until ordersJson.length()) {
                val item = ordersJson.optJSONObject(i) ?: continue
                orders += BackendOrderDecision(
                    isOrder = item.optBoolean("is_order", false),
                    pickup = item.optString("pickup", ""),
                    dropoff = item.optString("dropoff", ""),
                    remarks = item.optString("remarks", ""),
                    orderTime = item.optString("order_time", ""),
                    orderTimeType = item.optString("order_time_type", "unknown"),
                    confidence = item.optDouble("confidence", 0.0),
                    canAutoReply = item.optBoolean("can_auto_reply", false),
                    likelyTruncated = item.optBoolean("likely_truncated", false),
                    riskFlags = jsonArrayToStringList(item.optJSONArray("risk_flags")),
                    matchedRules = jsonArrayToStringList(item.optJSONArray("matched_rules")),
                    failureReason = item.optString("failure_reason", ""),
                    orderType = item.optString("order_type", "unknown")
                )
            }
            BackendNotificationDecisionResult(
                status = json.optString("status", ""),
                source = json.optString("source", "backend"),
                parserVersion = json.optString("parser_version", ""),
                decisionId = json.optString("decision_id", ""),
                orders = orders,
                errorMessage = json.optString("message", "")
            )
        } catch (e: Exception) {
            Log.w("API_LOG", "notification resolve parse failed: ${e.message}")
            null
        }
    }

    private fun jsonArrayToStringList(array: JSONArray?): List<String> {
        if (array == null) return emptyList()
        val out = mutableListOf<String>()
        for (i in 0 until array.length()) {
            val value = array.optString(i, "").trim()
            if (value.isNotBlank()) out += value
        }
        return out
    }

    fun sendLocationToServer(
        lat: Double, lng: Double, 
        mode: TrackingMode, 
        accuracy: Float = 0f,
        accX: Float = 0f, accY: Float = 0f, accZ: Float = 0f,
        gyroX: Float = 0f, gyroY: Float = 0f, gyroZ: Float = 0f,
        yaw: Float = 0f, gyroMag: Float = 0f,
        clientTsMs: Long = 0L,
        locationElapsedRealtimeNanos: Long = 0L,
        locationSpeedMps: Float = 0f,
        locationBearing: Float = 0f,
        locationProvider: String = ""
    ) {
        if (!canUseServer()) return
        val state = when(mode) {
            TrackingMode.STATIONARY -> "idle"
            TrackingMode.CLICKED -> "clicking"
            TrackingMode.MOVING -> "moving"
        }
        val json = JSONObject().apply {
            addClientIdentity(this)
            put("lat", lat)
            put("lng", lng)
            put("accuracy", accuracy)
            put("state", state)
            put("acc_x", accX)
            put("acc_y", accY)
            put("acc_z", accZ)
            put("gyro_x", gyroX)
            put("gyro_y", gyroY)
            put("gyro_z", gyroZ)
            put("yaw", yaw)
            put("gyro_mag", gyroMag)
            put("timestamp", getCurrentTimestamp()) // [修正] 加入客戶端時間戳
            if (clientTsMs > 0L) put("client_ts_ms", clientTsMs)
            if (locationElapsedRealtimeNanos > 0L) put("location_elapsed_realtime_nanos", locationElapsedRealtimeNanos)
            put("location_speed_mps", locationSpeedMps)
            put("location_bearing", locationBearing)
            put("location_provider", locationProvider)
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())
        client.newCall(authedRequestBuilder(SERVER_URL, "POST", bodyText).post(body).build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {}
            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) { response.close() }
        })
    }

    fun sendOrderToServer(order: CapturedOrder) {
        if (!canUseServer()) return
        val json = JSONObject().apply {
            put("id", order.id)
            addClientIdentity(this)
            put("road_name", order.roadName)
            put("dest_name", order.destination)
            put("lat", order.lat ?: 0.0) // [新增] 訂單發生時的實測緯度
            put("lng", order.lng ?: 0.0) // [新增] 訂單發生時的實測經度
            put("timestamp", getCurrentTimestamp()) // [新增] 訂單客戶端時間戳
        }
        val bodyText = json.toString()
        val body = bodyText.toRequestBody("application/json".toMediaType())
        client.newCall(authedRequestBuilder(SUBMIT_ORDER_URL, "POST", bodyText).post(body).build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.e("API_LOG", "訂單傳送至 A 機失敗: ${e.message}")
            }
            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                if (response.isSuccessful) {
                    val respBody = response.body?.string()
                    if (respBody != null) {
                        try {
                            val respJson = JSONObject(respBody)
                            val lat = respJson.optDouble("lat", Double.NaN)
                            val lng = respJson.optDouble("lng", Double.NaN)
                            val destLat = respJson.optDouble("dest_lat", Double.NaN)
                            val destLng = respJson.optDouble("dest_lng", Double.NaN)
                            val index = orders.indexOfFirst { it.id == order.id }
                            if (index != -1) {
                                val current = orders[index]
                                orders[index] = current.copy(
                                    lat = if (isTaiwanCoordinate(lat, lng)) lat else current.lat,
                                    lng = if (isTaiwanCoordinate(lat, lng)) lng else current.lng,
                                    pickupNavigationTarget = if (isTaiwanCoordinate(lat, lng)) "$lat,$lng" else current.pickupNavigationTarget,
                                    dropoffLat = if (isTaiwanCoordinate(destLat, destLng)) destLat else current.dropoffLat,
                                    dropoffLng = if (isTaiwanCoordinate(destLat, destLng)) destLng else current.dropoffLng
                                )
                                Log.d("API_LOG", "Server order coordinates applied: $lat,$lng -> $destLat,$destLng")
                            }
                        } catch (e: Exception) {
                            Log.e("API_LOG", "解析回傳座標失敗: ${e.message}")
                        }
                    }
                }
                response.close()
            }
        })
    }

    private fun prefetchLocalPickupCoordinate(order: CapturedOrder, allowGoogle: Boolean = false) {
        if (!canUseServer() ||
            order.isTagMessage ||
            order.isLikelyTruncated ||
            order.roadName.isBlank() ||
            (order.lat != null && order.lng != null)
        ) {
            return
        }

        val encodedAddress = URLEncoder.encode(order.roadName, "UTF-8")
        val modeQuery = if (allowGoogle) "allow_google=1" else "local_only=1"
        val url = "$LOCAL_GEOCODE_URL?address=$encodedAddress&$modeQuery"
        client.newCall(authedRequestBuilder(url).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.d("API_LOG", "Local pickup lookup unavailable: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    if (!it.isSuccessful) return
                    try {
                        val json = JSONObject(it.body?.string().orEmpty())
                        if (!allowGoogle && json.optString("mode") != "local_only") return
                        val lat = json.optDouble("lat", Double.NaN)
                        val lng = json.optDouble("lng", Double.NaN)
                        if (lat.isNaN() || lng.isNaN() ||
                            lat !in 20.0..26.5 || lng !in 118.0..123.5
                        ) {
                            return
                        }

                        val index = orders.indexOfFirst { current -> current.id == order.id }
                        if (index < 0) return
                        val current = orders[index]
                        if (current.lat != null && current.lng != null) return
                        orders[index] = current.copy(
                            lat = lat,
                            lng = lng,
                            pickupNavigationTarget = "$lat,$lng"
                        )
                        sendLogToServer(
                            if (allowGoogle) WireLog.REMOTE_PICKUP_RESOLVED else WireLog.LOCAL_PICKUP_RESOLVED,
                            "order_id=${order.id.take(80)}; mode=${json.optString("mode")}; pickup=${order.roadName.take(100)}; lat=$lat; lng=$lng"
                        )
                    } catch (e: Exception) {
                        Log.e("API_LOG", "Local pickup response invalid: ${e.message}")
                    }
                }
            }
        })
    }

    private fun prefetchLocalDropoffCoordinate(order: CapturedOrder, allowGoogle: Boolean = false) {
        if (!canUseServer() ||
            order.isTagMessage ||
            order.isLikelyTruncated ||
            order.destination.isBlank() ||
            (order.dropoffLat != null && order.dropoffLng != null)
        ) {
            return
        }

        val encodedAddress = URLEncoder.encode(order.destination, "UTF-8")
        val modeQuery = if (allowGoogle) "allow_google=1" else "local_only=1"
        val url = "$LOCAL_GEOCODE_URL?address=$encodedAddress&$modeQuery"
        client.newCall(authedRequestBuilder(url).get().build()).enqueue(object : okhttp3.Callback {
            override fun onFailure(call: okhttp3.Call, e: java.io.IOException) {
                Log.d("API_LOG", "Local dropoff lookup unavailable: ${e.message}")
            }

            override fun onResponse(call: okhttp3.Call, response: okhttp3.Response) {
                response.use {
                    if (!it.isSuccessful) return
                    try {
                        val json = JSONObject(it.body?.string().orEmpty())
                        if (!allowGoogle && json.optString("mode") != "local_only") return
                        val lat = json.optDouble("lat", Double.NaN)
                        val lng = json.optDouble("lng", Double.NaN)
                        if (lat.isNaN() || lng.isNaN() ||
                            lat !in 20.0..26.5 || lng !in 118.0..123.5
                        ) {
                            return
                        }

                        val index = orders.indexOfFirst { current -> current.id == order.id }
                        if (index < 0) return
                        val current = orders[index]
                        if (current.dropoffLat != null && current.dropoffLng != null) return
                        orders[index] = current.copy(dropoffLat = lat, dropoffLng = lng)
                        sendLogToServer(
                            if (allowGoogle) WireLog.REMOTE_DROPOFF_RESOLVED else WireLog.LOCAL_DROPOFF_RESOLVED,
                            "order_id=${order.id.take(80)}; mode=${json.optString("mode")}; dropoff=${order.destination.take(100)}; lat=$lat; lng=$lng"
                        )
                    } catch (e: Exception) {
                        Log.e("API_LOG", "Local dropoff response invalid: ${e.message}")
                    }
                }
            }
        })
    }

    private fun shouldSubmitOrderToServer(order: CapturedOrder): Boolean {
        if (order.isLikelyTruncated) {
            Log.d("API_LOG", "跳過截斷訂單上傳: ${order.id}")
            return false
        }
        return true
    }

    private fun normalizedOrderPickupKey(order: CapturedOrder): String {
        val compact = order.roadName.trim()
        if (compact.isBlank() || compact == "地址解析中..." || compact.contains("無指定")) return ""
        return compact.take(80)
    }

    private fun normalizedOrderDestinationKey(order: CapturedOrder): String {
        return order.destination.replace("\\s+".toRegex(), "").take(24)
    }

    private fun orderCompletenessScore(order: CapturedOrder): Int {
        var score = 0
        if (order.canAutoReply) score += 100
        if (order.destination.isNotBlank()) score += 40
        if (normalizedOrderPickupKey(order).isNotBlank()) score += 20
        if (!order.isLikelyTruncated) score += 10
        if (order.parserFailureReason == null) score += 5
        score += minOf(order.fullContent.length, 200) / 20
        return score
    }

    private fun duplicateOrderIndex(order: CapturedOrder): Int {
        if (order.isTagMessage) return -1
        val newPickup = normalizedOrderPickupKey(order)
        if (newPickup.isBlank()) return -1
        val newDest = normalizedOrderDestinationKey(order)

        return orders.indexOfFirst { existing ->
            if (existing.isTagMessage || existing.groupName != order.groupName) return@indexOfFirst false
            if (kotlin.math.abs(existing.timestamp - order.timestamp) > OrderReportConsolidationPolicy.MATCH_WINDOW_MS) return@indexOfFirst false
            val oldPickup = normalizedOrderPickupKey(existing)
            if (oldPickup != newPickup) return@indexOfFirst false
            val oldDest = normalizedOrderDestinationKey(existing)
            oldDest.isBlank() || newDest.isBlank() || oldDest == newDest
        }
    }

    fun findCompleteMatchForCondensedReport(order: CapturedOrder): CapturedOrder? {
        return OrderReportConsolidationPolicy.findCompleteMatch(order, orders.toList())
    }

    fun homecomingKeywordList(): List<String> {
        return homecomingKeywords
            .split(",", "，", "\n", "、", " ")
            .map { it.trim() }
            .filter { it.isNotBlank() }
            .distinct()
    }

    fun matchesHomecomingMode(order: CapturedOrder): Boolean {
        if (!isHomecomingMode) return true
        return matchesHomecomingKeywords(order)
    }

    private fun matchesHomecomingKeywords(order: CapturedOrder): Boolean {
        val keywords = homecomingKeywordList()
        if (keywords.isEmpty()) return false
        if (matchesHomecomingText(order, keywords)) return true
        return HomecomingDistrictMatcher.matchesAnyKeyword(keywords, order.dropoffLat, order.dropoffLng)
    }

    private fun matchesHomecomingText(order: CapturedOrder, keywords: List<String>): Boolean {
        val target = listOf(order.destination, order.remarks).joinToString(" ")
        if (target.isBlank()) return false
        return keywords.any { target.contains(it, ignoreCase = true) }
    }

    fun matchesDisplayMode(order: CapturedOrder): Boolean {
        return when (orderDisplayMode) {
            OrderDisplayMode.A -> true
            OrderDisplayMode.H -> matchesHomecomingKeywords(order)
            OrderDisplayMode.N -> {
                if (!isPremiumFeatureEnabled()) return false
                isNearbyOrderVisible(order)
            }
            OrderDisplayMode.F -> {
                if (!isPremiumFeatureEnabled()) return false
                fatOrderQualifies(order)
            }
        }
    }

    fun fatOrderQualifies(order: CapturedOrder): Boolean {
        if (!hasReliableFatOrderText(order)) return false
        val distanceKm = fatOrderBirdDistanceKm(order) ?: return false
        return if (isDistrictOnlyDropoff(order)) {
            distanceKm > D2
        } else {
            distanceKm >= D1
        }
    }

    fun fatOrderBadgeLabel(order: CapturedOrder): String? {
        if (!fatOrderQualifies(order)) return null
        return "肥單"
    }

    fun fatOrderDetailText(order: CapturedOrder): String? {
        val label = fatOrderBadgeLabel(order) ?: return null
        return label
    }

    private fun hasReliableFatOrderText(order: CapturedOrder): Boolean {
        if (order.isTagMessage || order.isLikelyTruncated) return false
        val pickup = order.roadName.trim()
        val dropoff = order.destination.trim()
        if (pickup.isBlank() || dropoff.isBlank()) return false
        if (hasFatOrderParserResidue(pickup) || hasFatOrderParserResidue(dropoff)) return false
        if (isCountyCityOnlyDropoff(order)) return false
        return if (isDistrictOnlyDropoff(order)) {
            isSpecificFatOrderLocation(pickup)
        } else {
            isSpecificFatOrderLocation(pickup) && isSpecificFatOrderLocation(dropoff)
        }
    }

    private fun hasFatOrderParserResidue(value: String): Boolean {
        val compact = value.replace("\\s+".toRegex(), "")
        return listOf(
            "的地點是",
            "的地方是",
            "解析上車",
            "解析下車",
            "發現符號",
            "報修種類",
            "來源:"
        ).any { compact.contains(it) }
    }

    private fun isSpecificFatOrderLocation(value: String): Boolean {
        val compact = value.replace("\\s+".toRegex(), "")
        if (compact.length < 4) return false
        if (isCountyCityOnlyText(compact) || isDistrictOnlyText(compact)) return false
        val hasAreaCue = Regex("[\\u4E00-\\u9FFF]{1,6}(市|縣|區|鄉|鎮)").containsMatchIn(compact)
        val hasRoadCue = Regex("(路|街|大道|段|巷|弄|號)").containsMatchIn(compact)
        val hasNumber = Regex("\\d").containsMatchIn(compact)
        val hasStrongLandmarkCue = Regex("(捷運站|火車站|車站|高鐵|機場|港|碼頭|醫院|學校|大學|百貨|商場|飯店|酒店|大樓)").containsMatchIn(compact)
        return (hasAreaCue && hasRoadCue) ||
            (hasRoadCue && hasNumber && compact.length >= 5) ||
            (hasStrongLandmarkCue && compact.length >= 5)
    }

    private fun isCountyCityOnlyText(value: String): Boolean {
        val compact = value
            .trim()
            .replace("\\s+".toRegex(), "")
            .replace("臺", "台")
        val normalized = compact.removeSuffix("市").removeSuffix("縣")
        return normalized in setOf(
            "台北", "新北", "基隆", "桃園", "新竹", "苗栗", "台中", "彰化",
            "南投", "雲林", "嘉義", "台南", "高雄", "屏東", "宜蘭", "花蓮",
            "台東", "澎湖", "金門", "連江"
        )
    }

    private fun isDistrictOnlyText(value: String): Boolean {
        val compact = value
            .trim()
            .replace("\\s+".toRegex(), "")
            .replace("臺", "台")
        return Regex("^[\\u4E00-\\u9FFF]{1,6}(區|鄉|鎮|市)$").matches(compact) &&
            !isCountyCityOnlyText(compact)
    }

    private fun isCountyCityOnlyDropoff(order: CapturedOrder): Boolean {
        return isCountyCityOnlyText(order.destination) ||
            HomecomingDistrictMatcher.isCountyCityNameOnly(order.destination)
    }

    private fun isDistrictOnlyDropoff(order: CapturedOrder): Boolean {
        return !isCountyCityOnlyDropoff(order) &&
            (isDistrictOnlyText(order.destination) ||
                HomecomingDistrictMatcher.isKnownDistrictNameOnly(order.destination))
    }

    fun fatOrderBirdDistanceKm(order: CapturedOrder): Double? {
        val pickupLat = order.lat ?: return null
        val pickupLng = order.lng ?: return null
        val dropoffLat = order.dropoffLat ?: return null
        val dropoffLng = order.dropoffLng ?: return null
        if (!isTaiwanCoordinate(pickupLat, pickupLng) || !isTaiwanCoordinate(dropoffLat, dropoffLng)) return null
        return haversineKm(pickupLat, pickupLng, dropoffLat, dropoffLng)
    }

    fun refreshFatOrderCoordinates(candidates: List<CapturedOrder>) {
        if (!isPremiumFeatureEnabled()) return
        if (fatGeocodeRequestedAtByOrderId.size > 500) fatGeocodeRequestedAtByOrderId.clear()

        candidates
            .asSequence()
            .filter {
                !it.isTagMessage &&
                    !it.isLikelyTruncated &&
                    it.roadName.isNotBlank() &&
                    it.destination.isNotBlank() &&
                    (it.lat == null || it.lng == null || it.dropoffLat == null || it.dropoffLng == null)
            }
            .take(60)
            .forEach { prefetchFatOrderCoordinatesIfNeeded(it) }
    }

    private fun prefetchSubmittedOrderCoordinates(order: CapturedOrder) {
        if (isPremiumFeatureEnabled() && hasReliableFatOrderText(order)) {
            prefetchFatOrderCoordinatesIfNeeded(order)
            return
        }
        prefetchLocalPickupCoordinate(order)
        prefetchLocalDropoffCoordinate(order)
    }

    private fun prefetchFatOrderCoordinatesIfNeeded(order: CapturedOrder) {
        if (!isPremiumFeatureEnabled()) return
        if (!hasReliableFatOrderText(order)) return
        if (order.lat != null && order.lng != null && order.dropoffLat != null && order.dropoffLng != null) return
        val now = System.currentTimeMillis()
        val lastRequestedAt = fatGeocodeRequestedAtByOrderId[order.id] ?: 0L
        if (now - lastRequestedAt < 300_000L) return
        fatGeocodeRequestedAtByOrderId[order.id] = now
        if (order.lat == null || order.lng == null) {
            prefetchLocalPickupCoordinate(order, allowGoogle = true)
        }
        if (order.dropoffLat == null || order.dropoffLng == null) {
            prefetchLocalDropoffCoordinate(order, allowGoogle = true)
        }
    }

    fun refreshHomecomingDropoffCoordinates(candidates: List<CapturedOrder>) {
        if (orderDisplayMode != OrderDisplayMode.H) return
        val keywords = homecomingKeywordList()
        if (keywords.isEmpty()) return
        val now = System.currentTimeMillis()
        if (homecomingGeocodeRequestedAtByOrderId.size > 500) homecomingGeocodeRequestedAtByOrderId.clear()

        candidates
            .asSequence()
            .filter {
                !it.isTagMessage &&
                    !it.isLikelyTruncated &&
                    it.destination.isNotBlank() &&
                    (it.dropoffLat == null || it.dropoffLng == null) &&
                    !matchesHomecomingText(it, keywords)
            }
            .take(20)
            .forEach { order ->
                val lastRequestedAt = homecomingGeocodeRequestedAtByOrderId[order.id] ?: 0L
                if (now - lastRequestedAt < 300_000L) return@forEach
                homecomingGeocodeRequestedAtByOrderId[order.id] = now
                prefetchLocalDropoffCoordinate(order, allowGoogle = true)
            }
    }

    fun nearbyEtaMinutes(order: CapturedOrder): Int? {
        return nearbyEtaMinutesByOrderId[order.id]?.takeIf { it >= 0 }
    }

    fun isNearbyOrderVisible(order: CapturedOrder): Boolean {
        if (!isPremiumFeatureEnabled()) return false
        val minutes = nearbyEtaMinutes(order) ?: return false
        return if (isReservationOrder(order)) {
            nearbyShowsReservationOrders && canReachReservationOnTime(order, minutes)
        } else {
            minutes <= currentNearbyMaxMinutes()
        }
    }

    fun isNearbyEtaWithinLimit(order: CapturedOrder): Boolean {
        val minutes = nearbyEtaMinutes(order) ?: return false
        return !isReservationOrder(order) && minutes <= currentNearbyMaxMinutes()
    }

    fun canReachReservationOnTime(
        order: CapturedOrder,
        etaMinutes: Int,
        nowMillis: Long = System.currentTimeMillis()
    ): Boolean {
        if (etaMinutes < 0) return false
        val reservationAt = extractReservationAtMillis(order, nowMillis) ?: return false
        val arrivalAt = nowMillis + etaMinutes * 60_000L
        return arrivalAt <= reservationAt
    }

    fun currentNearbyMaxMinutes(): Int {
        val calendar = Calendar.getInstance(TimeZone.getTimeZone("Asia/Taipei"))
        val hour = calendar.get(Calendar.HOUR_OF_DAY)
        return if (hour in 17..18) T2 else T1
    }

    fun isReservationOrder(order: CapturedOrder): Boolean {
        val time = order.orderTime.trim().replace("\\s+".toRegex(), "")
        if (time.isNotBlank() && !time.contains("現在") && !time.contains("即時") && !time.equals("now", ignoreCase = true)) {
            return true
        }
        val compact = order.fullContent.replace("\\s+".toRegex(), "")
        return compact.contains("預約") || compact.contains("预约")
    }

    internal fun extractReservationAtMillis(order: CapturedOrder, nowMillis: Long = System.currentTimeMillis()): Long? {
        val candidates = mutableListOf<String>()
        order.orderTime.trim().takeIf { it.isNotBlank() }?.let { candidates += it }
        order.fullContent
            .lineSequence()
            .map { it.trim() }
            .filter { line ->
                line.contains("預約") ||
                    line.contains("预约") ||
                    line.contains("時間") ||
                    line.contains("叫車時間") ||
                    line.contains("⏰")
            }
            .forEach { candidates += it }

        for (candidate in candidates) {
            parseReservationCandidate(candidate, nowMillis)?.let { return it }
        }
        return null
    }

    private fun parseReservationCandidate(raw: String, nowMillis: Long): Long? {
        val text = raw
            .replace("：", ":")
            .replace("／", "/")
            .replace("\\s+".toRegex(), " ")
            .trim()
        if (text.isBlank()) return null
        if (text.contains("現在") || text.contains("即時") || text.equals("now", ignoreCase = true)) return null

        val timeMatch = Regex("(?<!\\d)(\\d{1,2}):(\\d{2})(?!\\d)").find(text)
            ?: Regex("(?<!\\d)(\\d{3,4})(?!\\d)").find(text)
            ?: return null
        val hour: Int
        val minute: Int
        if (timeMatch.groupValues.size >= 3 && timeMatch.groupValues[2].isNotBlank()) {
            hour = timeMatch.groupValues[1].toIntOrNull() ?: return null
            minute = timeMatch.groupValues[2].toIntOrNull() ?: return null
        } else {
            val padded = timeMatch.groupValues[1].padStart(4, '0')
            hour = padded.take(2).toIntOrNull() ?: return null
            minute = padded.takeLast(2).toIntOrNull() ?: return null
        }
        if (hour !in 0..23 || minute !in 0..59) return null

        val tz = TimeZone.getTimeZone("Asia/Taipei")
        val now = Calendar.getInstance(tz).apply { timeInMillis = nowMillis }
        val result = Calendar.getInstance(tz).apply {
            timeInMillis = nowMillis
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
        }

        Regex("(?<!\\d)(\\d{1,2})/(\\d{1,2})(?!\\d)").find(text)?.let { date ->
            val month = date.groupValues[1].toIntOrNull()
            val day = date.groupValues[2].toIntOrNull()
            if (month != null && day != null && month in 1..12 && day in 1..31) {
                result.set(Calendar.MONTH, month - 1)
                result.set(Calendar.DAY_OF_MONTH, day)
            }
        }

        if (result.timeInMillis < now.timeInMillis - 6 * 60 * 60_000L) {
            result.add(Calendar.DAY_OF_MONTH, 1)
        }
        return result.timeInMillis
    }

    fun refreshNearbyEtas(originLat: Double, originLng: Double, candidates: List<CapturedOrder>) {
        if (!isPremiumFeatureEnabled()) {
            clearNearbyEtaState()
            nearbyFilterStatus = "附近：進階功能未開啟"
            return
        }
        if (!isTaiwanCoordinate(originLat, originLng)) {
            clearNearbyEtaState()
            nearbyFilterStatus = "附近：手機定位不可用"
            return
        }
        val now = System.currentTimeMillis()

        val eligibleOrders = candidates
            .asSequence()
            .filter { !it.isTagMessage && hasReliablePickupTarget(it) }
            .take(30)
            .toList()
        val eligibleIds = eligibleOrders.map { it.id }.toSet()
        pruneNearbyEtaState(eligibleIds)

        if (eligibleOrders.isEmpty()) {
            nearbyFilterStatus = "附近：目前沒有可計算 ETA 的上車點"
            return
        }

        val originMovedKm = nearbyLastOriginLat?.let { lat ->
            val lng = nearbyLastOriginLng ?: return@let null
            haversineKm(lat, lng, originLat, originLng)
        }
        val originMoved = originMovedKm == null || originMovedKm >= NEARBY_REFRESH_MOVE_KM
        val refreshExpired = now - nearbyLastRefreshAtMs >= NEARBY_REFRESH_INTERVAL_MS
        val hasMissingEta = eligibleOrders.any { nearbyEtaMinutesByOrderId[it.id] == null }
        val fullRefresh = originMoved || refreshExpired

        if (!fullRefresh && !hasMissingEta) {
            updateNearbyFilterStatus(eligibleOrders)
            return
        }

        if (fullRefresh) {
            clearNearbyEtaState()
            nearbyLastOriginLat = originLat
            nearbyLastOriginLng = originLng
            nearbyLastRefreshAtMs = now
        }

        val targets = if (fullRefresh) {
            eligibleOrders
        } else {
            eligibleOrders.filter { nearbyEtaMinutesByOrderId[it.id] == null }
        }
        nearbyFilterStatus = "附近：正在計算 ${targets.size} 筆 ETA"

        targets.forEach { order ->
            val lastRequestedAt = nearbyEtaRequestedAtByOrderId[order.id] ?: 0L
            if (!fullRefresh && now - lastRequestedAt < NEARBY_REFRESH_INTERVAL_MS) return@forEach
            nearbyEtaRequestedAtByOrderId[order.id] = now
            diagnosticScope.launch {
                val minutes = getEstimatedMinutes(originLat, originLng, buildEtaDestination(order))
                nearbyEtaMinutesByOrderId[order.id] = minutes
                updateNearbyFilterStatus(eligibleOrders)
                sendLogToServer(
                    WireLog.NEARBY_FILTER_ETA,
                    "order_id=${order.id.take(80)}; minutes=$minutes; pickup=${order.roadName.take(100)}"
                )
            }
        }
    }

    private fun clearNearbyEtaState() {
        nearbyEtaMinutesByOrderId.clear()
        nearbyEtaRequestedAtByOrderId.clear()
    }

    private fun pruneNearbyEtaState(activeOrderIds: Set<String>) {
        nearbyEtaMinutesByOrderId.keys.toList()
            .filter { it !in activeOrderIds }
            .forEach { nearbyEtaMinutesByOrderId.remove(it) }
        nearbyEtaRequestedAtByOrderId.keys.toList()
            .filter { it !in activeOrderIds }
            .forEach { nearbyEtaRequestedAtByOrderId.remove(it) }
    }

    private fun updateNearbyFilterStatus(eligibleOrders: List<CapturedOrder>) {
        val maxMinutes = currentNearbyMaxMinutes()
        val visibleCount = eligibleOrders.count { isNearbyOrderVisible(it) }
        val pendingCount = eligibleOrders.count { nearbyEtaMinutesByOrderId[it.id] == null }
        nearbyFilterStatus = when {
            pendingCount > 0 -> "附近：已更新 $visibleCount 筆，剩餘 $pendingCount 筆計算中"
            visibleCount > 0 -> "附近：符合條件 $visibleCount 筆"
            nearbyShowsReservationOrders -> "附近：暫無 ${maxMinutes} 分鐘內即時單或可準時抵達預約單"
            else -> "附近：暫無 ${maxMinutes} 分鐘內即時單"
        }
    }

    /*
        if (!isPremiumFeatureEnabled()) {
            nearbyFilterStatus = "附近：進階功能未開啟"
            return
        }
        if (!isTaiwanCoordinate(originLat, originLng)) {
            nearbyFilterStatus = "附近：手機定位不可用"
            return
        }
        val now = System.currentTimeMillis()
        if (nearbyEtaMinutesByOrderId.size > 500) nearbyEtaMinutesByOrderId.clear()
        if (nearbyEtaRequestedAtByOrderId.size > 500) nearbyEtaRequestedAtByOrderId.clear()

        val eligibleOrders = candidates
            .asSequence()
            .filter { !it.isTagMessage && hasReliablePickupTarget(it) }
            .take(30)
            .toList()

        if (eligibleOrders.isEmpty()) {
            nearbyFilterStatus = "附近：目前沒有可計算 ETA 的上車點"
            return
        }

        nearbyFilterStatus = "附近：正在計算 ${eligibleOrders.size} 筆 ETA"
        eligibleOrders.forEach { order ->
                val lastRequestedAt = nearbyEtaRequestedAtByOrderId[order.id] ?: 0L
                if (now - lastRequestedAt < 120_000L) return@forEach
                nearbyEtaRequestedAtByOrderId[order.id] = now
                diagnosticScope.launch {
                    val minutes = getEstimatedMinutes(originLat, originLng, buildEtaDestination(order))
                    nearbyEtaMinutesByOrderId[order.id] = minutes
                    val maxMinutes = currentNearbyMaxMinutes()
                    val visibleCount = nearbyEtaMinutesByOrderId.values.count { it in 0..maxMinutes }
                    nearbyFilterStatus = if (visibleCount > 0) {
                        "附近：${maxMinutes} 分鐘內 $visibleCount 筆，預約單一併顯示"
                    } else {
                        "附近：已計算，暫無 ${maxMinutes} 分鐘內即時單；預約單一併顯示"
                    }
                    sendLogToServer(
                        WireLog.NEARBY_FILTER_ETA,
                        "order_id=${order.id.take(80)}; minutes=$minutes; pickup=${order.roadName.take(100)}"
                    )
                }
        }
    }

    */

    private fun isTaiwanCoordinate(lat: Double, lng: Double): Boolean {
        return lat in 20.0..26.5 && lng in 118.0..123.5 && lat != 0.0 && lng != 0.0
    }

    private fun haversineKm(lat1: Double, lng1: Double, lat2: Double, lng2: Double): Double {
        val radiusKm = 6371.0
        val dLat = Math.toRadians(lat2 - lat1)
        val dLng = Math.toRadians(lng2 - lng1)
        val rLat1 = Math.toRadians(lat1)
        val rLat2 = Math.toRadians(lat2)
        val a = sin(dLat / 2) * sin(dLat / 2) +
            cos(rLat1) * cos(rLat2) * sin(dLng / 2) * sin(dLng / 2)
        val c = 2 * atan2(sqrt(a), sqrt(1 - a))
        return radiusKm * c
    }

    fun addOrder(context: Context, order: CapturedOrder) {
        if (!isMonitoringActive && !order.isTagMessage) return

        if (orders.any { it.id == order.id }) return

        val duplicateIndex = duplicateOrderIndex(order)
        if (duplicateIndex >= 0) {
            val existing = orders[duplicateIndex]
            if (orderCompletenessScore(order) > orderCompletenessScore(existing)) {
                orders[duplicateIndex] = order
                recordGridShown(order)
                if (isMonitoringActive && shouldSubmitOrderToServer(order)) {
                    sendOrderToServer(order)
                    prefetchSubmittedOrderCoordinates(order)
                }
            }
            return
        }

        orders.add(0, order)
        recordGridShown(order)
        if (isMonitoringActive && shouldSubmitOrderToServer(order)) {
            sendOrderToServer(order)
            prefetchSubmittedOrderCoordinates(order)
        }
        if (orders.size > 150) orders.removeAt(orders.size - 1)
    }

    fun addFailedParsing(context: Context, text: String) {
        if (failedParsings.none { it == text }) {
            failedParsings.add(0, text)
            if (failedParsings.size > 100) failedParsings.removeAt(failedParsings.size - 1)
            saveSettings(context) 
        }
    }

    fun addTaggedMentionMessage(
        context: Context,
        groupName: String,
        dispatcher: String,
        message: String,
        rawText: String,
        timestamp: Long
    ) {
        val normalizedMessage = message.ifBlank { rawText }.trim()
        if (normalizedMessage.isBlank()) return
        val id = "MENTION_${groupName}_${dispatcher}_${timestamp}_${normalizedMessage.hashCode()}"
        if (taggedMentionMessages.any { it.id == id }) return
        taggedMentionMessages.add(
            0,
            TaggedMentionMessage(
                id = id,
                groupName = groupName,
                dispatcher = dispatcher,
                message = normalizedMessage,
                rawText = rawText,
                timestamp = timestamp
            )
        )
        while (taggedMentionMessages.size > 30) {
            taggedMentionMessages.removeAt(taggedMentionMessages.size - 1)
        }
        saveSettings(context)
    }

    fun clearTaggedMentionMessages(context: Context) {
        taggedMentionMessages.clear()
        saveSettings(context)
    }

    fun clear(context: Context) {
        orders.clear(); runtimeOrderStates.clear(); failedParsings.clear(); taggedMentionMessages.clear(); clearActive(); lastProcessedOrderId = ""
        saveSettings(context)
    }

    @Synchronized
    fun clearActive() {
        activeGroupName = ""; activeDispatcher = ""; activeRoadName = ""; activeEta = ""; isApiReady = false; activeHoldForReview = false; activeMentionOnly = false; activeMentionVerified = false
        activeEtaOrderId = ""; activeEtaFallback = ""; activeEtaSource = ""
    }

    fun loadFromDisk(context: Context) {
        val prefs = context.getSharedPreferences("orders_cache", Context.MODE_PRIVATE)
        authCode = sanitizeAuthCode(SecurePrefs.getString(context, prefs, SecurePrefs.AUTH, "auth_code"))
        deviceUid = sanitizeDeviceUid(SecurePrefs.getString(context, prefs, SecurePrefs.DEVICE, "device_uid"))
        googleMapsApiKey = sanitizeGoogleMapsApiKey(SecurePrefs.getString(context, prefs, SecurePrefs.MAPS, "google_maps_api_key"))
        ensureDeviceUid(context)
        refreshClientIntegrity(context)
        isClientIdentityReady = prefs.getBoolean("client_identity_ready", false) &&
            authCode.matches(Regex("[A-Z0-9]{4,32}")) &&
            deviceUid.matches(Regex("[A-Za-z0-9]{4,128}"))
        serverAutomationEnabled = false
        serverObserveOnly = true
        serverPremiumEnabled = false
        lastClientConfigSuccessAt = 0L
        hasAcceptedPilotConsent = prefs.getBoolean("pilot_consent_accepted", false)
        pilotConsentAcceptedAt = prefs.getString("pilot_consent_accepted_at", "") ?: ""
        isHomecomingMode = prefs.getBoolean("hm", false)
        homecomingKeywords = prefs.getString("hk", "") ?: ""
        uiDisplaySize = runCatching {
            UiDisplaySize.valueOf(prefs.getString("ui_display_size", UiDisplaySize.STANDARD.name) ?: UiDisplaySize.STANDARD.name)
        }.getOrDefault(UiDisplaySize.STANDARD)
        nearbyShowsReservationOrders = prefs.getBoolean("nr", true)
        orderDisplayMode = runCatching {
            OrderDisplayMode.valueOf(prefs.getString("order_display_mode", "") ?: "")
        }.getOrElse {
            if (isHomecomingMode) OrderDisplayMode.H else OrderDisplayMode.A
        }
        isHomecomingMode = orderDisplayMode == OrderDisplayMode.H
        val savedUserTag = prefs.getString("user_tag", "") ?: ""
        userTag = if (savedUserTag == LEGACY_DEFAULT_USER_TAG) "" else savedUserTag
        
        val gStr = prefs.getString("group_mappings", "[]") ?: "[]"
        try {
            val gArr = JSONArray(gStr)
            groupMappings.clear()
            for (i in 0 until gArr.length()) {
                val obj = gArr.getJSONObject(i)
                val legacyValue = obj.optString("code", "")
                val savedCard = obj.optString("car_card", legacyValue)
                val carCard = if (savedCard.length > 20 || savedCard.contains("\n")) savedCard else ""
                groupMappings.add(obj.getString("name") to carCard)
            }
        } catch (e: Exception) {}

        val dStr = prefs.getString("allowed_dispatchers", "[]") ?: "[]"
        try {
            val dArr = JSONArray(dStr)
            allowedDispatchers.clear()
            for (i in 0 until dArr.length()) { allowedDispatchers.add(dArr.getString(i)) }
        } catch (e: Exception) {}

        val ignoredCandidateGroupStr = prefs.getString("ignored_notification_group_candidates", "[]") ?: "[]"
        try {
            val arr = JSONArray(ignoredCandidateGroupStr)
            ignoredNotificationGroupCandidates.clear()
            for (i in 0 until arr.length()) {
                val value = cleanNotificationCandidate(arr.getString(i), maxLength = 120)
                if (isUsableNotificationGroupCandidate(value)) ignoredNotificationGroupCandidates.add(value)
            }
        } catch (e: Exception) {}

        val ignoredCandidateDispatcherStr = prefs.getString("ignored_notification_dispatcher_candidates", "[]") ?: "[]"
        try {
            val arr = JSONArray(ignoredCandidateDispatcherStr)
            ignoredNotificationDispatcherCandidates.clear()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val group = cleanNotificationCandidate(obj.optString("group", ""), maxLength = 120)
                val dispatcher = cleanNotificationCandidate(obj.optString("dispatcher", ""), maxLength = 80)
                if (group.isNotBlank() && dispatcher.isNotBlank()) {
                    ignoredNotificationDispatcherCandidates.add(group to dispatcher)
                }
            }
        } catch (e: Exception) {}

        val candidateGroupStr = prefs.getString("notification_group_candidates", "[]") ?: "[]"
        try {
            val arr = JSONArray(candidateGroupStr)
            notificationGroupCandidates.clear()
            for (i in 0 until arr.length()) {
                val value = arr.getString(i)
                if (isUsableNotificationGroupCandidate(value) && !isIgnoredNotificationGroupCandidate(value)) {
                    notificationGroupCandidates.add(value)
                }
            }
        } catch (e: Exception) {}

        val candidateDispatcherStr = prefs.getString("notification_dispatcher_candidates", "[]") ?: "[]"
        try {
            val arr = JSONArray(candidateDispatcherStr)
            notificationDispatcherCandidates.clear()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val group = cleanNotificationCandidate(obj.optString("group", ""), maxLength = 120)
                val dispatcher = cleanNotificationCandidate(obj.optString("dispatcher", ""), maxLength = 80)
                if (group.isNotBlank() && dispatcher.isNotBlank() &&
                    !isIgnoredNotificationDispatcherCandidate(group, dispatcher)
                ) {
                    notificationDispatcherCandidates.add(group to dispatcher)
                }
            }
        } catch (e: Exception) {}

        val fStr = prefs.getString("failed_parsings", "[]") ?: "[]"
        try {
            val fArr = JSONArray(fStr)
            failedParsings.clear()
            for (i in 0 until fArr.length()) { failedParsings.add(fArr.getString(i)) }
        } catch (e: Exception) {}

        val mentionStr = prefs.getString("tagged_mention_messages", "[]") ?: "[]"
        try {
            val arr = JSONArray(mentionStr)
            taggedMentionMessages.clear()
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val message = obj.optString("message", "").trim()
                val rawText = obj.optString("raw_text", "").trim()
                if (message.isBlank() && rawText.isBlank()) continue
                taggedMentionMessages.add(
                    TaggedMentionMessage(
                        id = obj.optString("id", "MENTION_${i}_${message.hashCode()}"),
                        groupName = obj.optString("group", ""),
                        dispatcher = obj.optString("dispatcher", ""),
                        message = message.ifBlank { rawText },
                        rawText = rawText,
                        timestamp = obj.optLong("timestamp", 0L)
                    )
                )
            }
            while (taggedMentionMessages.size > 30) {
                taggedMentionMessages.removeAt(taggedMentionMessages.size - 1)
            }
        } catch (e: Exception) {}
        
        // 啟動時順便抓取過濾規則與動態標籤
        fetchClientConfig()
        fetchUnicodeFilters()
        fetchDynamicTags()
    }

    fun saveSettings(context: Context) {
        val prefs = context.getSharedPreferences("orders_cache", Context.MODE_PRIVATE)
        SecurePrefs.putString(context, prefs, SecurePrefs.AUTH, sanitizeAuthCode(authCode))
        SecurePrefs.putString(context, prefs, SecurePrefs.DEVICE, sanitizeDeviceUid(deviceUid))
        SecurePrefs.putString(context, prefs, SecurePrefs.MAPS, sanitizeGoogleMapsApiKey(googleMapsApiKey))
        prefs.edit {
            remove("auth_code")
            remove("device_uid")
            remove("google_maps_api_key")
            putBoolean("client_identity_ready", isClientIdentityReady)
            putBoolean("pilot_consent_accepted", hasAcceptedPilotConsent)
            putString("pilot_consent_accepted_at", pilotConsentAcceptedAt)
            putBoolean("hm", orderDisplayMode == OrderDisplayMode.H)
            putString("order_display_mode", orderDisplayMode.name)
            putString("ui_display_size", uiDisplaySize.name)
            putBoolean("nr", nearbyShowsReservationOrders)
            putString("hk", homecomingKeywords)
            putString("user_tag", userTag)
            
            val gArr = JSONArray()
            groupMappings.forEach {
                gArr.put(JSONObject().apply {
                    put("name", it.first)
                    put("car_card", it.second)
                })
            }
            putString("group_mappings", gArr.toString())
            
            val dArr = JSONArray()
            allowedDispatchers.forEach { dArr.put(it) }
            putString("allowed_dispatchers", dArr.toString())

            val candidateGroupArr = JSONArray()
            notificationGroupCandidates.forEach { candidateGroupArr.put(it) }
            putString("notification_group_candidates", candidateGroupArr.toString())

            val candidateDispatcherArr = JSONArray()
            notificationDispatcherCandidates.forEach {
                candidateDispatcherArr.put(JSONObject().apply {
                    put("group", it.first)
                    put("dispatcher", it.second)
                })
            }
            putString("notification_dispatcher_candidates", candidateDispatcherArr.toString())

            val ignoredCandidateGroupArr = JSONArray()
            ignoredNotificationGroupCandidates.forEach { ignoredCandidateGroupArr.put(it) }
            putString("ignored_notification_group_candidates", ignoredCandidateGroupArr.toString())

            val ignoredCandidateDispatcherArr = JSONArray()
            ignoredNotificationDispatcherCandidates.forEach {
                ignoredCandidateDispatcherArr.put(JSONObject().apply {
                    put("group", it.first)
                    put("dispatcher", it.second)
                })
            }
            putString("ignored_notification_dispatcher_candidates", ignoredCandidateDispatcherArr.toString())

            val fArr = JSONArray()
            failedParsings.forEach { fArr.put(it) }
            putString("failed_parsings", fArr.toString())

            val mentionArr = JSONArray()
            taggedMentionMessages.forEach {
                mentionArr.put(JSONObject().apply {
                    put("id", it.id)
                    put("group", it.groupName)
                    put("dispatcher", it.dispatcher)
                    put("message", it.message)
                    put("raw_text", it.rawText)
                    put("timestamp", it.timestamp)
                })
            }
            putString("tagged_mention_messages", mentionArr.toString())
        }
    }
}
