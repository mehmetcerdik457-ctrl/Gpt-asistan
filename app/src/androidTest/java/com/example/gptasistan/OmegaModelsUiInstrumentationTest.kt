package com.example.gptasistan
import android.accessibilityservice.AccessibilityService
import android.util.Log
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Gerçek emülatörde gerçek MainActivity arayüzü: cihaz kimlik doğrulama ekranı otomasyonla geçilemediği için
 * kilit YALNIZ yansıma ile açılır (bu bir cihaz kilidi testi değildir). Sonra gerçek pencerede erişilebilirlik
 * ağacından (UiAutomation) ekranda görünen metinler okunur ve dosyaya yazılır.
 */
@RunWith(AndroidJUnit4::class)
class OmegaModelsUiInstrumentationTest {
    private fun views(v: View): List<View> = listOf(v) + if (v is ViewGroup) (0 until v.childCount).flatMap { views(v.getChildAt(it)) } else emptyList()
    private fun texts(n: AccessibilityNodeInfo?, out: MutableList<String>) {
        if (n == null) return
        n.text?.let { out += it.toString() }
        n.contentDescription?.let { out += it.toString() }
        for (i in 0 until n.childCount) texts(n.getChild(i), out)
    }
    private fun screenTexts(): List<String> {
        val ui = InstrumentationRegistry.getInstrumentation().uiAutomation
        Thread.sleep(1500)
        val out = mutableListOf<String>()
        ui.windows.forEach { w -> texts(w.root, out) }
        return out.filter { it.isNotBlank() }
    }
    private fun back() {
        InstrumentationRegistry.getInstrumentation().uiAutomation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK)
        Thread.sleep(800)
    }
    @Test fun modelsAndAgentsAreVisibleOnRealScreen() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val app = ctx.applicationContext
        InstrumentationSafety.requireDisposableEmulator(app)
        val log = StringBuilder()
        val scenario = ActivityScenario.launch(MainActivity::class.java)
        try {
            scenario.onActivity { a ->
                val build = MainActivity::class.java.getDeclaredMethod("buildContent", android.os.Bundle::class.java).apply { isAccessible = true }
                build.invoke(a, null)
                MainActivity::class.java.getDeclaredField("appUnlocked").apply { isAccessible = true }.setBoolean(a, true)
                val root = MainActivity::class.java.getDeclaredField("contentRoot").apply { isAccessible = true }.get(a) as View
                root.visibility = View.VISIBLE
                a.setContentView(root)
            }
            val main = screenTexts()
            log.appendLine("ANA_EKRAN: " + main.joinToString(" || "))
            assertTrue("Ana ekranda model özeti yok: $main", main.any { it.startsWith("Seçili Model:") && it.contains("8 model tanımlı") && it.contains("12 ajan") })
            assertTrue(main.any { it == "OMEGA · Modeller" }); assertTrue(main.any { it == "Ajan Hub" })

            scenario.onActivity { a -> views(a.window.decorView).filterIsInstance<Button>().first { it.text == "OMEGA · Modeller" }.performClick() }
            val models = screenTexts()
            log.appendLine("MODELLER_DIYALOG: " + models.joinToString(" || "))
            listOf("OpenAI", "Gemini", "Claude", "Grok").forEach { k -> assertTrue("$k ekranda yok: $models", models.any { it.contains(k) }) }
            back()

            scenario.onActivity { a -> views(a.window.decorView).filterIsInstance<Button>().first { it.text == "Ajan Hub" }.performClick() }
            val agents = screenTexts()
            log.appendLine("AJAN_DIYALOG: " + agents.joinToString(" || "))
            assertTrue("Ajan listesi ekranda yok: $agents", agents.any { it.contains("Kod yazma ajanı") } && agents.any { it.startsWith("Ajan · ") })
            back()
        } finally {
            Log.i("OMEGA_UI_EVIDENCE", log.toString())
            runCatching {
                val dir = File(ctx.getExternalFilesDir(null), "ui-evidence").apply { mkdirs() }
                File(dir, "omega-models-ui.txt").writeText(log.toString())
            }
            scenario.close()
            app.deleteDatabase("kral_local.db"); app.deleteDatabase("kral_local.db.plaintext-legacy"); app.deleteDatabase("kral_local.db.cipher-staging")
        }
    }
}
