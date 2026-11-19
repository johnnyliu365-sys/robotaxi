package com.example.myapplication

/** One ETA reply per jump. All transitions are owned by A2 on the main looper. */
internal class EtaReplySendPolicy(val identity: Identity) {
    data class Identity(val orderId: String, val group: String, val jumpGeneration: Long)

    enum class HoldReason(val code: String) {
        STALE_ATTEMPT("stale_attempt"),
        AUTOMATION_DISABLED("automation_disabled"),
        DEBUG_MODE("debug_mode"),
        REVIEW_REQUIRED("active_hold_for_review"),
        MENTION_UNVERIFIED("mention_unverified"),
        ETA_UNAVAILABLE("eta_unavailable"),
        ROOT_UNAVAILABLE("root_unavailable"),
        WRONG_PACKAGE("wrong_package"),
        WRONG_WINDOW("wrong_window"),
        HEADER_UNVERIFIED("header_unverified"),
        COMPOSER_UNAVAILABLE("composer_unavailable"),
        DRAFT_UNREADABLE("draft_unreadable"),
        DRAFT_MISMATCH("draft_mismatch"),
        SEND_UNAVAILABLE("send_button_not_found"),
        SNAPSHOT_FAILED("snapshot_failed"),
        PASTE_REJECTED("paste_rejected"),
        PASTE_FAILED("paste_failed"),
        SCHEDULE_FAILED("schedule_failed"),
        DEADLINE("deadline_exceeded"),
        CLICK_REJECTED("click_rejected"),
        CLICK_FAILED("click_failed"),
        CLICK_OVERRUN("click_overrun")
    }

    private enum class Phase { WAITING_FOR_ETA, WAITING_FOR_DRAFT, CLICK_CLAIMED, FINISHED }
    private var phase: Phase = Phase.WAITING_FOR_ETA
    private var pasteStartedAt: Long = 0L
    var pasteAcceptedAtWallMs: Long? = null
        private set
    var clickObservation: ClickObservation? = null
        private set

    data class ClickObservation(val returnedAtWallMs: Long, val accepted: Boolean)

    val waitingForEta: Boolean get() = phase == Phase.WAITING_FOR_ETA
    val waitingForDraft: Boolean get() = phase == Phase.WAITING_FOR_DRAFT

    fun startPaste(now: Long): Boolean {
        if (!waitingForEta) return false
        pasteStartedAt = now
        phase = Phase.WAITING_FOR_DRAFT
        return true
    }

    fun elapsed(now: Long): Long = now - pasteStartedAt

    fun mayStartClick(now: Long): Boolean = elapsed(now) in 0L..DEADLINE_MS

    fun recordPasteAccepted(observedAtWallMs: Long): Unit {
        pasteAcceptedAtWallMs = observedAtWallMs
    }

    fun recordClickReturn(observedAtWallMs: Long, accepted: Boolean): Unit {
        clickObservation = ClickObservation(observedAtWallMs, accepted)
    }

    fun claimClick(now: Long): Boolean {
        if (!waitingForDraft || !mayStartClick(now)) return false
        phase = Phase.CLICK_CLAIMED
        return true
    }

    fun finish(): Boolean {
        if (phase == Phase.FINISHED) return false
        phase = Phase.FINISHED
        return true
    }

    companion object {
        const val DEADLINE_MS: Long = 200L
        const val DRAFT_POLL_MS: Long = 10L
    }
}
