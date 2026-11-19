package com.example.myapplication

import android.app.Application
import android.app.Notification
import android.content.Intent
import android.os.Bundle
import android.os.HandlerThread
import android.os.Parcelable
import android.os.UserHandle
import android.service.notification.StatusBarNotification
import android.text.SpannableString
import java.lang.reflect.InvocationTargetException
import java.lang.reflect.Method
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Assert.assertThrows
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [24, 29, 30], manifest = Config.NONE, application = Application::class)
class MasterNotificationEnvelopeCompatTest {
    private lateinit var listener: A1

    @Before
    fun createSyntheticListener(): Unit {
        listener = A1()
    }

    @After
    fun disposeSyntheticWorker(): Unit {
        val worker: HandlerThread = field(listener, "workerThread") as HandlerThread
        worker.quitSafely()
        worker.join(3000L)
        check(!worker.isAlive) { "Synthetic listener worker did not stop" }
    }

    @Test
    fun readsOrderedCurrentAndHistoricThroughA1(): Unit {
        val rawText: String = " \t臺灣 🚕\n第二行\u3000\n "
        val first: Bundle = message(SpannableString(rawText))
        val repeated: Bundle = message(" 重複 ")
        val entries: Array<Parcelable?> = arrayOf(first, repeated, repeated)
        val extras: Bundle = Bundle().apply {
            putParcelableArray(Notification.EXTRA_MESSAGES, entries)
            putParcelableArray(Notification.EXTRA_HISTORIC_MESSAGES, arrayOf(message(" 歷史 ")))
            putCharSequence(Notification.EXTRA_TEXT, " 非訊息 ")
        }
        val notification: Notification = Notification().apply { this.extras = extras }
        val current: List<String> = listOf("臺灣 🚕\n第二行", "重複", "重複")
        val historic: List<String> = listOf("歷史")
        assertEquals(current, read(extras, Notification.EXTRA_MESSAGES))
        assertEquals(historic, read(extras, Notification.EXTRA_HISTORIC_MESSAGES))
        assertEquals(
            listOf("EXTRA_TEXT" to "非訊息", "EXTRA_MESSAGES" to current.joinToString("\n"),
                "EXTRA_HISTORIC_MESSAGES" to "歷史"),
            candidates(notification)
        )

        val status: StatusBarNotification = StatusBarNotification(
            "synthetic.fixture", "synthetic.fixture", 1, null, 10000, 0, 0, notification,
            UserHandle.getUserHandleForUid(10000), 1L
        )
        val evidence: Any = checkNotNull(
            invoke(method("buildNotificationEvidence", StatusBarNotification::class.java), status)
        )
        assertEquals(current, field(evidence, "messages"))
        assertEquals(historic, field(evidence, "historicMessages"))
        assertSame(extras, field(evidence, "extrasRaw"))
        assertSame(entries, extras.getParcelableArray(Notification.EXTRA_MESSAGES))
        assertEquals(rawText, first.getCharSequence("text").toString())
        assertEquals(1L, first.getLong("time"))
        assertEquals(setOf(Notification.EXTRA_MESSAGES, Notification.EXTRA_HISTORIC_MESSAGES,
            Notification.EXTRA_TEXT), extras.keySet())
    }

    @Test
    fun skipsMalformedEntriesWithoutLosingLaterValidOnes(): Unit {
        val current: String = Notification.EXTRA_MESSAGES
        val historic: String = Notification.EXTRA_HISTORIC_MESSAGES
        val missingText: Bundle = Bundle().apply { putLong("time", 1L) }
        val missingTime: Bundle = Bundle().apply { putCharSequence("text", "missing time") }
        val wrongTextType: Bundle = Bundle().apply { putInt("text", 2); putLong("time", 1L) }
        val malformed: Array<Parcelable?> = arrayOf(
            null, Intent("synthetic.non.bundle"), Bundle(), missingText, missingTime, message(null),
            message(""), message(" \t\n "), wrongTextType
        )
        val invalidExtras: List<Bundle> = listOf(
            Bundle(),
            Bundle().apply { putParcelableArray(current, null) },
            Bundle().apply { putParcelableArray(current, emptyArray<Parcelable>()) },
            Bundle().apply { putString(current, "not an array") },
            Bundle().apply { putParcelableArray(current, malformed) }
        )
        for (extras: Bundle in invalidExtras) {
            extras.putParcelableArray(historic, arrayOf(message("歷史")))
            assertEquals(emptyList<String>(), read(extras, current))
            assertEquals(listOf("歷史"), read(extras, historic))
            assertEquals(
                listOf("EXTRA_HISTORIC_MESSAGES" to "歷史"),
                candidates(Notification().apply { this.extras = extras })
            )
        }
        val extras: Bundle = Bundle().apply {
            putParcelableArray(current, arrayOf(malformed[0], message("第一"), *malformed, message("第二")))
        }
        assertEquals(listOf("第一", "第二"), read(extras, current))
        assertEquals(emptyList<String>(), read(extras, historic))
    }

    @Test
    fun unexpectedTextFailureIsNotSilentlyConvertedToSuccess(): Unit {
        val failure: IllegalStateException = IllegalStateException("synthetic text failure")
        val extras: Bundle = Bundle().apply {
            putParcelableArray(Notification.EXTRA_MESSAGES, arrayOf(message(FailingText(failure))))
        }
        val thrown: IllegalStateException = assertThrows(IllegalStateException::class.java) {
            read(extras, Notification.EXTRA_MESSAGES)
        }
        assertSame(failure, thrown)
    }

    private fun read(extras: Bundle, key: String): List<String> {
        val decoder: Method = method("extractMessagingTexts", Bundle::class.java, String::class.java)
        return (invoke(decoder, extras, key) as List<*>).map { item: Any? -> item as String }
    }

    private fun candidates(notification: Notification): List<Pair<String, String>> {
        val extractor: Method = method("extractNotificationTextCandidates", Notification::class.java)
        return (invoke(extractor, notification) as List<*>).map { item: Any? ->
            val candidate: Any = checkNotNull(item)
            (field(candidate, "source") as String) to (field(candidate, "text") as String)
        }
    }

    private fun method(name: String, vararg parameterTypes: Class<*>): Method =
        A1::class.java.getDeclaredMethod(name, *parameterTypes).apply { isAccessible = true }

    private fun invoke(method: Method, vararg arguments: Any): Any? =
        try {
            method.invoke(listener, *arguments)
        } catch (failure: InvocationTargetException) {
            throw failure.targetException
        }

    private fun field(target: Any, name: String): Any? =
        target.javaClass.getDeclaredField(name).apply { isAccessible = true }.get(target)

    private fun message(text: CharSequence?): Bundle = Bundle().apply {
        putCharSequence("text", text)
        putLong("time", 1L)
    }

    private class FailingText(private val failure: IllegalStateException) : CharSequence {
        override val length: Int = 1
        override fun get(index: Int): Char = 'x'
        override fun subSequence(startIndex: Int, endIndex: Int): CharSequence = "x"
        override fun toString(): String = throw failure
    }
}
