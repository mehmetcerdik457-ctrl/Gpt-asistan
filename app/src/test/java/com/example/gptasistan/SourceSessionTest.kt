package com.example.gptasistan

import android.os.Looper
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.LooperMode
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Real executor/retained ViewModel; synthetic source responder, no live server. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
@LooperMode(LooperMode.Mode.PAUSED)
class SourceSessionTest {
    @Test fun noModelRequiredAndFailedRequestRetryRetainsIdAcrossRecreation() {
        OwnerGateway.clear()
        val worker = Executors.newSingleThreadExecutor()
        val owner = ViewModelStore()
        val requests = mutableListOf<SourceSession.Request>()
        val session = SourceSession(worker) {
            requests.add(it)
            if (requests.size == 1) throw java.io.IOException("synthetic network loss")
            SourceSession.Result.Sources(OwnerSourceInspection.SourceList(emptyList(), false))
        }
        owner.put("sources", session)
        try {
            val request = SourceSession.Request("https://owner.example", "Mehmet", "list")
            assertTrue(session.submit(request))
            worker.submit {}.get(5, TimeUnit.SECONDS); shadowOf(Looper.getMainLooper()).idle()
            assertTrue(session.state.value!!.error)
            assertFalse(session.retry("https://different.example", "Mehmet"))
            assertFalse(session.retry(request.base, "OtherOwner"))
            // The Activity's next ViewModelProvider reads the retained instance.
            val recreated = ViewModelProvider(owner, object : ViewModelProvider.Factory {}).get("sources", SourceSession::class.java)
            assertSame(session, recreated)
            assertTrue(recreated.retry(request.base, request.owner))
            worker.submit {}.get(5, TimeUnit.SECONDS); shadowOf(Looper.getMainLooper()).idle()
            assertFalse(session.state.value!!.error)
            assertEquals(listOf(request.requestId, request.requestId), requests.map { it.requestId })
            assertTrue(OwnerGateway.verifiedModels(request.base, request.owner).isEmpty())
        } finally { owner.clear(); assertTrue(worker.awaitTermination(5, TimeUnit.SECONDS)) }
    }

    @Test fun duplicateTapCannotStartConcurrentOperationAndSelectionIsScoped() {
        val worker = Executors.newSingleThreadExecutor()
        val owner = ViewModelStore()
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val session = SourceSession(worker) {
            entered.countDown(); check(release.await(5, TimeUnit.SECONDS))
            SourceSession.Result.Evidence(OwnerSourceInspection.Evidence(
                "app.apk", 10, "a".repeat(64), "android_apk", "VERIFIED_FILE", null))
        }
        owner.put("sources", session)
        try {
            val request = SourceSession.Request("https://owner.example", "Mehmet", "inspect", "app.apk")
            assertTrue(session.submit(request)); assertTrue(entered.await(5, TimeUnit.SECONDS))
            assertFalse(session.submit(request))
            release.countDown()
            worker.submit {}.get(5, TimeUnit.SECONDS); shadowOf(Looper.getMainLooper()).idle()
            assertEquals("app.apk", session.selectedSourceFor(request.base, request.owner))
            assertNull(session.selectedSourceFor(request.base, "AnotherOwner"))
            assertNull(session.selectedSourceFor("https://other.example", request.owner))
        } finally { release.countDown(); owner.clear(); assertTrue(worker.awaitTermination(5, TimeUnit.SECONDS)) }
    }
}
