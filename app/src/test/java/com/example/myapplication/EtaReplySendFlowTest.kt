package com.example.myapplication

import android.app.Application
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Message
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityWindowInfo
import java.time.Duration
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.annotation.LooperMode
import org.robolectric.annotation.RealObject
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowAccessibilityNodeInfo
import org.robolectric.shadows.ShadowAccessibilityService
import org.robolectric.shadows.ShadowAccessibilityWindowInfo
import org.robolectric.shadows.ShadowLog
import org.robolectric.shadows.ShadowSystemClock
import org.robolectric.util.ReflectionHelpers.ClassParameter

@RunWith(RobolectricTestRunner::class)
@Config(
    sdk = [30],
    manifest = Config.NONE,
    application = Application::class,
    shadows = [EtaReplyNodeShadow::class, EtaReplyHandlerShadow::class]
)
@LooperMode(LooperMode.Mode.PAUSED)
class EtaReplySendFlowTest {
    private lateinit var service: A2
    private lateinit var clipboard: ClipboardManager
    private lateinit var surface: ShadowAccessibilityService

    @Before
    fun setUp(): Unit {
        service = Robolectric.buildService(A2::class.java).create().get()
        surface = Shadow.extract(service)
        clipboard = service.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        resetAuthority()
    }

    private fun resetAuthority(): Unit {
        OrderRepository.isDebugMode = false
        OrderRepository.isClientIdentityReady = true
        setPermissionFlag("setServerAutomationEnabled", true)
        setPermissionFlag("setServerObserveOnly", false)
        val setter: java.lang.reflect.Method = OrderRepository::class.java
            .getDeclaredMethod("setLastClientConfigSuccessAt", Long::class.javaPrimitiveType)
        setter.isAccessible = true
        setter.invoke(OrderRepository, System.currentTimeMillis())
    }

    private fun setPermissionFlag(setterName: String, enabled: Boolean): Unit {
        val setter: java.lang.reflect.Method = OrderRepository::class.java
            .getDeclaredMethod(setterName, Boolean::class.javaPrimitiveType)
        setter.isAccessible = true
        setter.invoke(OrderRepository, enabled)
    }

    @After
    fun reset(): Unit {
        EtaReplyHandlerShadow.nextFailure = null
        OrderRepository.clearActive()
        OrderRepository.groupMappings.clear()
        OrderRepository.isClientIdentityReady = false
        A2.currentProcessingOrderId = ""
    }

    @Test
    fun legacyConfiguredCardMustNeverPasteOrSendAfterEta(): Unit {
        for (mentionRequired: Boolean in listOf(false, true)) {
            val fixture: Fixture = activate(mentionRequired)
            invokeReply(fixture)
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(1))
            assertEquals(listOf("eta"), fixture.pasteLabels)
            assertEquals(listOf(fixture.fullDraft), fixture.clickedDrafts)
            assertWireStage("eta_pasted")
            assertWireStage("send_clicked")
            assertEquals(1, wireRecords(WireLog.ETA_REPLY_PREPARED).size)
            assertEquals(1, wireRecords(WireLog.ETA_REPLY_SENT).size)
            assertEquals(0, wireRecords(WireLog.ETA_REPLY_HELD).size)
            assertTrue(wireRecords(WireLog.ETA_REPLY_SENT).single().contains("clicked=true"))
        }
    }

    @Test
    @Config(sdk = [27, 28])
    fun versionedHeaderEvidenceThroughRealReplyStage(): Unit {
        for (mention: Boolean in listOf(false, true)) {
            val eligible: Fixture = activate(mention, "versioned-positive")
            invokeReply(eligible)
            drain()
            assertEquals(listOf("eta"), eligible.pasteLabels)
            assertEquals(listOf(eligible.fullDraft), eligible.clickedDrafts)
            assertOutcome("sent")
        }
        val wrongHeader: Fixture = activate(true, "versioned-body")
        wrongHeader.header.text = "Different visible header"
        wrongHeader.messageHeading.text = wrongHeader.group
        invokeReply(wrongHeader)
        drain()
        assertNoClick(wrongHeader, "header_unverified")
        println("sdk=" + Build.VERSION.SDK_INT + "; eligible=2; successes=2; bodyHeadingRejected=1")
    }

    @Test
    fun freshExactComposerAndCurrentAuthorityRequired(): Unit {
        val cases: List<Pair<String, (Fixture) -> Unit>> = listOf(
            "wrong_package" to { f: Fixture -> f.root.packageName = "test.other" },
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle("Dispatch Other") },
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle(f.group + " 2") },
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle(null) },
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle("") },
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle("  ") },
            "header_unverified" to { f: Fixture -> f.header.text = null },
            "header_unverified" to { f: Fixture -> f.header.text = "" },
            "header_unverified" to { f: Fixture -> f.header.text = " " },
            "header_unverified" to { f: Fixture -> f.header.setBoundsInScreen(Rect(0, 260, 500, 320)) },
            "header_unverified" to { f: Fixture ->
                f.header.text = "Other header"
                f.messageHeading.text = f.group
            },
            "header_unverified" to { f: Fixture -> nodeShadow(f.root).addChild(f.header) },
            "root_unavailable" to { _: Fixture -> surface.setRootInActiveWindow(null) },
            "header_unverified" to { f: Fixture -> surface.setRootInActiveWindow(f.emptyRoot) },
            "composer_unavailable" to { f: Fixture -> f.input.isEditable = false },
            "send_button_not_found" to { f: Fixture -> f.send.isClickable = false },
            "draft_unreadable" to { f: Fixture -> f.input.text = null },
            "draft_mismatch" to { f: Fixture -> f.input.text = "" },
            "draft_mismatch" to { f: Fixture -> f.input.text = "  " },
            "draft_mismatch" to { f: Fixture -> f.input.text = "@Other Test Road" },
            "draft_mismatch" to { f: Fixture -> f.input.text = f.expectedPrefix + " unrelated" },
            "mention_unverified" to { _: Fixture -> OrderRepository.activeMentionVerified = false },
            "automation_disabled" to { _: Fixture -> setPermissionFlag("setServerAutomationEnabled", false) },
            "automation_disabled" to { _: Fixture -> OrderRepository.isClientIdentityReady = false },
            "stale_attempt" to { _: Fixture -> A2.currentProcessingOrderId = "not-current" },
            "stale_attempt" to { _: Fixture -> A2.currentProcessingOrderId = "" }
        )
        for ((index: Int, test: Pair<String, (Fixture) -> Unit>) in cases.withIndex()) {
            resetAuthority()
            val fixture: Fixture = activate(true, "negative-" + index)
            test.second(fixture)
            invokeReply(fixture)
            drain()
            assertNoClick(fixture, test.first)
        }

        val delayedCases: List<Pair<String, (Fixture) -> Unit>> = listOf(
            "wrong_window" to { f: Fixture -> windowShadow(f).setTitle("Switched Group") },
            "wrong_window" to { f: Fixture -> windowShadow(f).setActive(false) },
            "draft_mismatch" to { f: Fixture -> f.input.text = f.fullDraft + " unrelated" },
            "mention_unverified" to { _: Fixture -> OrderRepository.activeMentionVerified = false },
            "automation_disabled" to { _: Fixture -> setPermissionFlag("setServerAutomationEnabled", false) },
            "automation_disabled" to { _: Fixture -> OrderRepository.isClientIdentityReady = false },
            "debug_mode" to { _: Fixture -> OrderRepository.isDebugMode = true },
            "active_hold_for_review" to { _: Fixture -> OrderRepository.activeHoldForReview = true }
        )
        for ((index: Int, test: Pair<String, (Fixture) -> Unit>) in delayedCases.withIndex()) {
            resetAuthority()
            val fixture: Fixture = activate(true, "flipped-" + index)
            fixture.afterPaste = { test.second(fixture) }
            invokeReply(fixture)
            drain()
            assertEquals(listOf("eta"), fixture.pasteLabels)
            assertNoClick(fixture, test.first)
        }
        println("freshExactComposerAndCurrentAuthorityRequired negatives=" + (cases.size + delayedCases.size))
    }

    @Test
    fun deadlineAndOneShot(): Unit {
        for (offset: Long in listOf(199L, 200L)) {
            val fixture: Fixture = activate(false, "boundary-" + offset)
            fixture.afterPaste = { ShadowSystemClock.advanceBy(Duration.ofMillis(offset)) }
            invokeReply(fixture)
            invokeReply(fixture)
            fixture.onClick = {
                invokeReply(fixture)
                val event: AccessibilityEvent = AccessibilityEvent.obtain(AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED)
                event.packageName = "jp.naver.line.android"
                service.onAccessibilityEvent(event)
                event.recycle()
            }
            drain()
            assertEquals(listOf(fixture.fullDraft), fixture.clickedDrafts)
            assertEquals(listOf(offset), fixture.clickLatencies)
            assertOutcome("sent")
        }

        val notReady: Fixture = activate(false, "not-ready")
        notReady.readyAtMs = 201L
        invokeReply(notReady)
        drain()
        assertNoClick(notReady, "deadline_exceeded")

        val lateCallback: Fixture = activate(false, "late-callback")
        lateCallback.afterPaste = { ShadowSystemClock.advanceBy(Duration.ofMillis(201)) }
        invokeReply(lateCallback)
        drain()
        assertNoClick(lateCallback, "deadline_exceeded")
        assertWireStage("eta_pasted")
        assertTrue(wireRecords(WireLog.AUTOMATION_TIMING).none { it.contains("stage=send_clicked;") })
        assertEquals(1, wireRecords(WireLog.ETA_REPLY_PREPARED).size)
        assertEquals(1, wireRecords(WireLog.ETA_REPLY_HELD).size)
        assertEquals(0, wireRecords(WireLog.ETA_REPLY_SENT).size)

        val overrun: Fixture = activate(true, "overrun")
        overrun.readyAtMs = 200L
        overrun.clickReturnDelayMs = 1L
        invokeReply(overrun)
        drain()
        assertEquals(listOf(overrun.fullDraft), overrun.clickedDrafts)
        assertEquals(listOf(201L), overrun.clickLatencies)
        assertOutcome("click_overrun")

        val stale: Fixture = activate(true, "superseded")
        stale.afterPaste = {
            // The next jump can have the very same millisecond and order ID.
            A2.lastJumpRequestedAtMs = A2.lastJumpRequestedAtMs
        }
        invokeReply(stale)
        drain()
        assertNoClick(stale, "stale_attempt")
        assertEquals(stale.group, OrderRepository.activeGroupName)

        val staleBeforeStage: Fixture = activate(true, "superseded-before-stage")
        A2.lastJumpRequestedAtMs = A2.lastJumpRequestedAtMs
        invokeReply(staleBeforeStage)
        drain()
        assertNoClick(staleBeforeStage, "stale_attempt")
        assertEquals(emptyList<String>(), staleBeforeStage.pasteLabels)
    }

    @Test
    fun effectFailureStopsWithoutRetry(): Unit {
        data class EffectCase(val reason: String, val beganClick: Boolean, val configure: (Fixture) -> Unit)
        val cases: List<EffectCase> = listOf(
            EffectCase("paste_rejected", false) { f: Fixture -> f.pasteAccepted = false },
            EffectCase("paste_failed", false) { f: Fixture -> f.afterPaste = { throw IllegalStateException("synthetic failure") } },
            EffectCase("draft_unreadable", false) { f: Fixture -> f.afterPaste = { f.input.text = null } },
            EffectCase("schedule_failed", false) { f: Fixture ->
                f.afterPaste = { EtaReplyHandlerShadow.nextFailure = EtaReplyHandlerShadow.Failure.REJECT }
            },
            EffectCase("schedule_failed", false) { f: Fixture ->
                f.afterPaste = { EtaReplyHandlerShadow.nextFailure = EtaReplyHandlerShadow.Failure.THROW }
            },
            EffectCase("click_rejected", true) { f: Fixture -> f.clickAccepted = false },
            EffectCase("click_failed", true) { f: Fixture -> f.onClick = { throw IllegalStateException("synthetic failure") } }
        )
        for ((index: Int, test: EffectCase) in cases.withIndex()) {
            val fixture: Fixture = activate(true, "effect-" + index)
            test.configure(fixture)
            invokeReply(fixture)
            drain() // Recoverable exceptions must not escape the A2 callback.
            assertEquals(listOf("eta"), fixture.pasteLabels)
            assertEquals(if (test.beganClick) 1 else 0, fixture.clickedDrafts.size)
            assertHeldShape(test.reason)
            assertOutcome(test.reason)
        }
    }

    @Test
    fun offlineDistributionReportsAllEligibleAttempts(): Unit {
        val latencies: MutableList<Long> = mutableListOf()
        val reasons: MutableMap<String, Int> = linkedMapOf()
        val offsets: List<Long> = (0L..200L step 4L).toList()
        val eligible: Int = offsets.size * 2
        var timelySuccesses: Int = 0
        for (mention: Boolean in listOf(false, true)) {
            for (offset: Long in offsets) {
                val fixture: Fixture = activate(mention, "distribution-" + offset)
                fixture.readyAtMs = offset
                invokeReply(fixture)
                drain()
                val outcome: String = currentOutcome()
                reasons[outcome] = (reasons[outcome] ?: 0) + 1
                if (outcome == "sent") timelySuccesses++
                if (outcome == "sent" || outcome == "click_overrun") latencies.addAll(fixture.clickLatencies)
                assertEquals(1, fixture.pasteLabels.size)
                if (fixture.clickedDrafts.isNotEmpty()) assertEquals(listOf(fixture.fullDraft), fixture.clickedDrafts)
            }
        }
        val sorted: List<Long> = latencies.sorted()
        fun nearestRank(percent: Int): Long? = sorted.getOrNull(((percent * sorted.size + 99) / 100) - 1)
        val deadlineMisses: Int = (reasons["deadline_exceeded"] ?: 0) + (reasons["click_overrun"] ?: 0)
        println("eligible=" + eligible + "; successes=" + timelySuccesses + "; p95=" + nearestRank(95) +
            "; p99=" + nearestRank(99) + "; max=" + sorted.lastOrNull() +
            "; deadlineMisses=" + deadlineMisses + "; reasons=" + reasons)
        assertEquals(eligible, timelySuccesses)
        assertEquals(eligible, sorted.size)
        assertTrue(sorted.distinct().size > 10)
        assertEquals(200L, sorted.last())
    }

    private fun drain(): Unit = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(700))

    private fun assertNoClick(fixture: Fixture, reason: String): Unit {
        assertEquals(reason, emptyList<String>(), fixture.clickedDrafts)
        assertOutcome(reason)
        if (reason != "stale_attempt") assertHeldShape(reason)
    }

    private fun currentOutcome(): String = ShadowLog.getLogsForTag("EtaReply").single().msg.substringBefore(' ')

    private fun assertOutcome(reason: String): Unit = assertEquals(reason, currentOutcome())

    private fun wireRecords(tag: String): List<String> = ShadowLog.getLogsForTag("REPO_LOG")
        .map { it.msg }
        .filter { it.startsWith("[" + tag + "] ") }

    private fun assertWireStage(stage: String): Unit {
        val stages: List<String> = wireRecords(WireLog.AUTOMATION_TIMING)
            .filter { it.contains("stage=" + stage + ";") }
        assertEquals(stage, 1, stages.size)
    }

    private fun assertHeldShape(reason: String): Unit {
        val finalRecord: String = ShadowLog.getLogsForTag("REPO_LOG").last { it.msg.contains("event=final_action;") }.msg
        assertTrue(finalRecord, finalRecord.contains("send_result=prefill_hold; hold_reason=" + reason + ";"))
    }

    private fun windowShadow(fixture: Fixture): ShadowAccessibilityWindowInfo = Shadow.extract(fixture.window)

    private class Fixture(
        val orderId: String,
        val group: String,
        val expectedPrefix: String,
        val root: AccessibilityNodeInfo,
        val input: AccessibilityNodeInfo,
        val header: AccessibilityNodeInfo,
        val send: AccessibilityNodeInfo,
        val emptyRoot: AccessibilityNodeInfo,
        val window: AccessibilityWindowInfo,
        val messageHeading: AccessibilityNodeInfo,
        val jumpGeneration: Long,
        val pasteLabels: MutableList<String> = mutableListOf(),
        val clickedDrafts: MutableList<String> = mutableListOf(),
        val clickLatencies: MutableList<Long> = mutableListOf(),
        var pasteAt: Long = 0L,
        var readyAtMs: Long = 0L,
        var clickReturnDelayMs: Long = 0L,
        var pasteAccepted: Boolean = true,
        var clickAccepted: Boolean = true,
        var afterPaste: () -> Unit = {},
        var onClick: () -> Unit = {}
    ) {
        val fullDraft: String get() = expectedPrefix + " 10"
    }

    private fun activate(mentionRequired: Boolean, suffix: String = "0"): Fixture {
        ShadowLog.clear()
        val group: String = if (mentionRequired) "Dispatch Test" else "MW測試派單"
        val orderId: String = "synthetic-" + mentionRequired + "-" + suffix
        val prefix: String = if (mentionRequired) "@Dispatcher Test Test Road" else " Test Road"
        val window: AccessibilityWindowInfo = AccessibilityWindowInfo.obtain()
        val windowShadow: ShadowAccessibilityWindowInfo = Shadow.extract(window)
        windowShadow.setId(42)
        windowShadow.setType(AccessibilityWindowInfo.TYPE_APPLICATION)
        windowShadow.setTitle(group)
        windowShadow.setActive(true)
        windowShadow.setBoundsInScreen(Rect(0, 0, 500, 1000))
        fun node(type: String, label: String?, bounds: Rect): AccessibilityNodeInfo {
            val item: AccessibilityNodeInfo = AccessibilityNodeInfo.obtain()
            item.className = type
            item.packageName = "jp.naver.line.android"
            item.text = label
            item.isVisibleToUser = true
            item.setBoundsInScreen(bounds)
            nodeShadow(item).setAccessibilityWindowInfo(window)
            return item
        }
        val root: AccessibilityNodeInfo = node("android.widget.FrameLayout", null, Rect(0, 0, 500, 1000))
        val emptyRoot: AccessibilityNodeInfo = node("android.widget.FrameLayout", null, Rect(0, 0, 500, 1000))
        val header: AccessibilityNodeInfo = node("android.widget.TextView", group, Rect(0, 0, 500, 70))
        markHeading(header)
        val input: AccessibilityNodeInfo = node("android.widget.EditText", prefix, Rect(0, 900, 400, 980))
        input.isEditable = true
        input.isEnabled = true
        val send: AccessibilityNodeInfo = node("android.widget.Button", "Send", Rect(400, 900, 500, 980))
        send.isClickable = true
        send.isEnabled = true
        val messageList: AccessibilityNodeInfo = node("android.widget.ListView", null, Rect(0, 75, 500, 880))
        messageList.isScrollable = true
        val messageHeading: AccessibilityNodeInfo = node("android.widget.TextView", null, Rect(0, 80, 500, 150))
        markHeading(messageHeading)
        nodeShadow(messageList).addChild(messageHeading)
        listOf(header, messageList, input, send).forEach(nodeShadow(root)::addChild)
        windowShadow.setRoot(root)
        surface.setRootInActiveWindow(root)
        A2.lastJumpRequestedAtMs = System.currentTimeMillis()
        val generation: java.lang.reflect.Field = A2::class.java.getDeclaredField("jumpGeneration")
        generation.isAccessible = true
        val fixture: Fixture = Fixture(
            orderId, group, prefix, root, input, header, send, emptyRoot, window, messageHeading, generation.getLong(null)
        )

        nodeShadow(input).setOnPerformActionListener { action: Int, _: Bundle? ->
            if (action != AccessibilityNodeInfo.ACTION_PASTE) return@setOnPerformActionListener false
            val clip: android.content.ClipData = requireNotNull(clipboard.primaryClip)
            val label: String = clip.description.label.toString()
            fixture.pasteLabels += label
            if (label == "eta") fixture.pasteAt = SystemClock.uptimeMillis()
            if (!fixture.pasteAccepted) return@setOnPerformActionListener false
            val composed: String = input.text.toString() + clip.getItemAt(0).text
            if (fixture.readyAtMs == 0L) input.text = composed else {
                Handler(Looper.getMainLooper()).postDelayed({ input.text = composed }, fixture.readyAtMs)
            }
            fixture.afterPaste()
            true
        }
        nodeShadow(send).setOnPerformActionListener { action: Int, _: Bundle? ->
            if (action != AccessibilityNodeInfo.ACTION_CLICK) return@setOnPerformActionListener false
            fixture.clickedDrafts += input.text.toString()
            fixture.onClick()
            ShadowSystemClock.advanceBy(Duration.ofMillis(fixture.clickReturnDelayMs))
            fixture.clickLatencies += SystemClock.uptimeMillis() - fixture.pasteAt
            if (fixture.clickAccepted) input.text = ""
            fixture.clickAccepted
        }

        OrderRepository.groupMappings.clear()
        OrderRepository.groupMappings.add(group to "Synthetic configured vehicle card")
        OrderRepository.activeGroupName = group
        OrderRepository.activeRoadName = "Test Road"
        OrderRepository.activeDispatcher = if (mentionRequired) "Dispatcher Test" else ""
        OrderRepository.activeMentionVerified = true
        OrderRepository.activeHoldForReview = false
        OrderRepository.activeMentionOnly = false
        OrderRepository.beginEtaDecision(orderId, "10", readyImmediately = true)
        A2.currentProcessingOrderId = orderId
        return fixture
    }

    private fun invokeReply(fixture: Fixture): Unit {
        val stage: java.lang.reflect.Method = A2::class.java
            .getDeclaredMethod("waitForApiAndFinalize", String::class.java, String::class.java, Long::class.javaPrimitiveType)
        stage.isAccessible = true
        stage.invoke(service, fixture.orderId, fixture.group, fixture.jumpGeneration)
    }

    private fun nodeShadow(node: AccessibilityNodeInfo): ShadowAccessibilityNodeInfo = Shadow.extract(node)

    private fun markHeading(node: AccessibilityNodeInfo): Unit {
        if (Build.VERSION.SDK_INT >= 28) node.isHeading = true
        else node.collectionItemInfo = AccessibilityNodeInfo.CollectionItemInfo.obtain(0, 1, 0, 1, true, false)
    }
}

/** Synthetic replacement for Android's IPC lookup, not for A2's send decision. */
@Implements(AccessibilityNodeInfo::class)
class EtaReplyNodeShadow : ShadowAccessibilityNodeInfo() {
    @RealObject private lateinit var node: AccessibilityNodeInfo

    @Implementation
    protected fun findAccessibilityNodeInfosByText(query: String): List<AccessibilityNodeInfo> {
        val matches: MutableList<AccessibilityNodeInfo> = mutableListOf()
        val nodes: ArrayDeque<AccessibilityNodeInfo> = ArrayDeque()
        nodes.add(node)
        while (nodes.isNotEmpty()) {
            val current: AccessibilityNodeInfo = nodes.removeFirst()
            if (current.text?.contains(query, ignoreCase = true) == true ||
                current.contentDescription?.contains(query, ignoreCase = true) == true
            ) {
                matches.add(current)
            }
            for (index: Int in 0 until current.childCount) current.getChild(index)?.let(nodes::addLast)
        }
        return matches
    }
}

/** Android scheduler failures are consumed once; all other messages reach the real synthetic looper. */
@Implements(Handler::class)
class EtaReplyHandlerShadow {
    @RealObject private lateinit var handler: Handler

    enum class Failure { REJECT, THROW }

    @Implementation
    protected fun sendMessageAtTime(message: Message, uptimeMillis: Long): Boolean {
        val failure: Failure? = nextFailure
        nextFailure = null
        return when (failure) {
            Failure.REJECT -> false
            Failure.THROW -> throw IllegalStateException("synthetic scheduler failure")
            null -> Shadow.directlyOn<Boolean, Handler>(
                handler, Handler::class.java, "sendMessageAtTime",
                ClassParameter.from(Message::class.java, message),
                ClassParameter.from(Long::class.javaPrimitiveType, uptimeMillis)
            )
        }
    }

    companion object {
        var nextFailure: Failure? = null
    }
}
