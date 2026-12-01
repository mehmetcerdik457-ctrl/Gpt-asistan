package com.example.gptasistan

import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowDialog

/** Lock-screen regressions use no private database, network, SMTP or device credential success. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
class MainActivityGateTest {
    @Test fun purchaseReturnIntentCannotBypassFreshOwnerUnlockOrLaunchBillingWhileLocked() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        val returnIntent = MainActivity::class.java.getDeclaredField("returnToPlayStatus").apply { isAccessible = true }
        val billing = MainActivity::class.java.getDeclaredField("playBillingUi").apply { isAccessible = true }
        val keyguard = activity.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        shadowOf(keyguard).setIsDeviceSecure(true)
        try {
            returnIntent.setBoolean(activity, true) // Nonsecret accepted-checkout recovery marker only.
            controller.pause().stop().start().resume().visible()
            assertPublicHome(activity)
            assertNull(billing.get(activity))
            assertNull(shadowOf(activity).nextStartedActivityForResult)
            allViews(activity.window.decorView).filterIsInstance<Button>()
                .single { it.id == R.id.unlock_button }.performClick()
            val credential = shadowOf(activity).nextStartedActivityForResult
            assertNotNull(credential)
            assertEquals(4701, credential.requestCode)
            shadowOf(activity).receiveResult(credential.intent, Activity.RESULT_CANCELED, null)
            assertNull(billing.get(activity))
            assertTrue(returnIntent.getBoolean(activity))
            assertPublicHome(activity)
        } finally { controller.pause().stop().destroy() }
    }

    @Test fun reminderTapRelocksAnExistingForegroundSessionWithoutRequiringOnStop() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        val unlocked = MainActivity::class.java.getDeclaredField("appUnlocked").apply { isAccessible = true }
        try {
            unlocked.setBoolean(activity, true)
            controller.newIntent(Intent(activity, MainActivity::class.java).setAction(LocalTaskReminders.OPEN_ACTION))
            assertFalse(unlocked.getBoolean(activity))
            assertPublicHome(activity)
            assertNull(shadowOf(activity).nextStartedActivityForResult)
        } finally { controller.pause().stop().destroy() }
    }

    @Test fun emailVerificationRequiresDeviceCredentialAndDoesNotReplaceGateway() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        val preferences = activity.getSharedPreferences("kral_model", Context.MODE_PRIVATE)
        preferences.edit().clear().putString("endpoint", "https://gateway.example").commit()
        val keyguard = activity.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        shadowOf(keyguard).setIsDeviceSecure(true)
        try {
            activity.confirmVerifiedEmail("https://untrusted.example", "user@example.com")
            val credential = shadowOf(activity).nextStartedActivityForResult
            assertNotNull(credential)
            assertEquals(4701, credential.requestCode)
            assertPublicHome(activity)
            assertEquals("https://gateway.example", preferences.getString("endpoint", ""))
            assertFalse(preferences.contains("otp_endpoint"))
            shadowOf(activity).receiveResult(credential.intent, Activity.RESULT_CANCELED, null)
            assertPublicHome(activity)
            assertEquals("https://gateway.example", preferences.getString("endpoint", ""))
        } finally { controller.pause().stop().destroy(); preferences.edit().clear().commit() }
    }

    @Test fun mailboxVerificationCannotOpenHistoryOnDeviceWithoutSecureLock() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        val keyguard = activity.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        shadowOf(keyguard).setIsDeviceSecure(false)
        try {
            activity.confirmVerifiedEmail("https://mail.example", "user@example.com")
            assertNull(shadowOf(activity).nextStartedActivityForResult)
            assertPublicHome(activity)
            val dialog = ShadowDialog.getLatestDialog()
            assertTrue(dialog.isShowing)
            assertTrue(dialog.window!!.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0)
            assertTrue(allText(dialog.window!!.decorView).contains("güvenli ekran kilidi"))
        } finally { controller.pause().stop().destroy() }
    }

    @Test fun backgroundVerificationIsIgnoredAndDialogsDismissBeforeRelock() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        try {
            assertPublicHome(activity)
            // Isolate the optional email dialog lifecycle; the public home has no email form.
            MainActivity::class.java.getDeclaredMethod("showEmailOtp").apply { isAccessible = true }.invoke(activity)
            val dialog = ShadowDialog.getLatestDialog()
            assertTrue(dialog.isShowing)
            controller.pause().stop()
            assertFalse(dialog.isShowing)
            activity.confirmVerifiedEmail("https://mail.example", "user@example.com")
            assertNull(shadowOf(activity).nextStartedActivityForResult)
            controller.start().resume().visible()
            assertPublicHome(activity)
        } finally { controller.pause().stop().destroy() }
    }

    @Test fun emailFormKeepsItsEndpointSeparateFromConfiguredModelGateway() {
        val controller = Robolectric.buildActivity(MainActivity::class.java).create().start().resume().visible()
        val activity = controller.get()
        val preferences = activity.getSharedPreferences("kral_model", Context.MODE_PRIVATE)
        preferences.edit().clear().putString("endpoint", "https://gateway.example")
            .putString("otp_endpoint", "https://mail.example").commit()
        try {
            assertPublicHome(activity)
            // Isolate the optional email dialog lifecycle; the public home has no email form.
            MainActivity::class.java.getDeclaredMethod("showEmailOtp").apply { isAccessible = true }.invoke(activity)
            val inputs = allViews(ShadowDialog.getLatestDialog().window!!.decorView).filterIsInstance<EditText>()
            assertEquals("https://mail.example", inputs.first().text.toString())
            assertEquals("https://gateway.example", preferences.getString("endpoint", ""))
        } finally { controller.pause().stop().destroy(); preferences.edit().clear().commit() }
    }

    private fun assertPublicHome(activity: MainActivity) {
        val text = allText(activity.window.decorView)
        assertTrue(text.contains("OMEGA · Modeller ve Ajanlar"))
        assertTrue(text.contains("8 model · 12 ajan"))
        assertTrue(text.contains("Sohbet ve ayarlar"))
        assertFalse(text.contains("Kilidi aç"))
        assertFalse(text.contains("E-posta ile doğrula"))
        val unlocked = MainActivity::class.java.getDeclaredField("appUnlocked").apply { isAccessible = true }
        assertFalse(unlocked.getBoolean(activity))
    }

    private fun allViews(view: View): List<View> = listOf(view) + if (view is ViewGroup)
        (0 until view.childCount).flatMap { allViews(view.getChildAt(it)) } else emptyList()

    private fun allText(view: View) = allViews(view).filterIsInstance<TextView>().joinToString(" ") { it.text }
}
