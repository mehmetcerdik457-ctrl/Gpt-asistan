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
        if (android.os.Build.VERSION.SDK_INT >= 26) n.hintText?.let { out += it.toString() }
        for (i in 0 until n.childCount) texts(n.getChild(i), out)
    }
    private fun ui(): android.app.UiAutomation {
        val ui = InstrumentationRegistry.getInstrumentation().getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)
        ui.serviceInfo = ui.serviceInfo.apply {
            flags = flags or android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS or
                android.accessibilityservice.AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS
        }
        return ui
    }
    private fun screenTexts(): List<String> {
        val ui = ui()
        var out = listOf<String>()
        for (i in 0 until 10) {
            Thread.sleep(700)
            val l = mutableListOf<String>()
            texts(ui.rootInActiveWindow, l)
            ui.windows.forEach { w -> texts(w.root, l) }
            out = l.filter { it.isNotBlank() }
            if (out.isNotEmpty()) break
        }
        return out
    }
    private fun allNodes(): List<AccessibilityNodeInfo> {
        val ui = ui()
        var out = mutableListOf<AccessibilityNodeInfo>()
        for (attempt in 0 until 10) {
            out = mutableListOf()
            fun walk(n: AccessibilityNodeInfo?) { if (n == null) return; out += n; for (i in 0 until n.childCount) walk(n.getChild(i)) }
            walk(ui.rootInActiveWindow); ui.windows.forEach { walk(it.root) }
            if (out.any { !it.text.isNullOrBlank() }) break
            Thread.sleep(500)
        }
        return out
    }
    private fun findNode(pred: (String) -> Boolean): AccessibilityNodeInfo? {
        for (attempt in 0 until 10) {
            allNodes().firstOrNull { n -> n.text?.toString()?.let(pred) == true }?.let { return it }
            Thread.sleep(500)
        }
        return null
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
            assertTrue(main.any { it.equals("OMEGA · Modeller", true) }); assertTrue(main.any { it.equals("Ajan Hub", true) })

            scenario.onActivity { a -> views(a.window.decorView).filterIsInstance<Button>().first { it.text == "OMEGA · Modeller" }.performClick() }
            val models = screenTexts()
            log.appendLine("MODELLER_DIYALOG: " + models.joinToString(" || "))
            listOf("OpenAI", "Gemini", "Claude", "Grok").forEach { k -> assertTrue("$k ekranda yok: $models", models.any { it.contains(k) }) }
            OmegaModelCatalog.providers.forEach { p -> assertTrue("Model satiri yok: ${p.title}", models.any { it.contains(p.title) }) }
            log.appendLine("MODEL_KONTROL: ${OmegaModelCatalog.providers.size}/${OmegaModelCatalog.providers.size} model ekranda PASS")
            back()

            scenario.onActivity { a -> views(a.window.decorView).filterIsInstance<Button>().first { it.text == "Ajan Hub" }.performClick() }
            val agents = screenTexts()
            log.appendLine("AJAN_DIYALOG: " + agents.joinToString(" || "))
            assertTrue("Ajan listesi ekranda yok: $agents", agents.any { it.contains("Kod yazma ajanı") } && agents.any { it.startsWith("Ajan · ") })
            val seen = agents.toMutableSet()
            for (step in 0 until 6) {
                val agentRow = allNodes().lastOrNull { it.text?.toString()?.startsWith("Ajan · ") == true }
                var list: AccessibilityNodeInfo? = agentRow?.parent
                while (list != null && !list.isScrollable) list = list.parent
                val scrolled = list?.performAction(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD) == true
                if (!scrolled && agentRow != null) {
                    val r = android.graphics.Rect(); agentRow.getBoundsInScreen(r)
                    InstrumentationRegistry.getInstrumentation().uiAutomation
                        .executeShellCommand("input swipe ${r.centerX()} ${r.centerY()} ${r.centerX()} ${maxOf(0, r.centerY() - 900)} 400").close()
                }
                log.appendLine("AJAN_KAYDIRMA_ADIM_$step: scrollAction=$scrolled")
                Thread.sleep(900)
                seen += screenTexts()
            }
            val missing = OmegaAgentProfiles.all.filter { p -> seen.none { it == "Ajan · " + p.title } }
            log.appendLine("AJAN_KAYDIRMA_SONRASI: " + seen.filter { it.startsWith("Ajan · ") }.sorted().joinToString(" || "))
            assertTrue("Ekranda gorunmeyen ajanlar: ${missing.map { it.title }}", missing.isEmpty())
            log.appendLine("AJAN_KONTROL: ${OmegaAgentProfiles.all.size}/${OmegaAgentProfiles.all.size} ajan ekranda PASS")
            back()
            scenario.onActivity { a -> views(a.window.decorView).filterIsInstance<Button>().first { it.text == "Ayarlar · API Anahtarı" }.performClick() }
            val keys = screenTexts()
            log.appendLine("API_ANAHTARI_DIYALOG: " + keys.joinToString(" || "))
            listOf("Gemini", "Grok", "OpenAI").forEach { k -> assertTrue("$k anahtar satiri yok: $keys", keys.any { it.contains(k) && it.contains("API anahtarı") }) }
            val geminiNode = findNode { it.contains("Gemini") && it.contains("API anahtarı") }
            assertNotNull("Gemini satiri erisilebilirlik agacinda bulunamadi", geminiNode)
            geminiNode!!
            var target: AccessibilityNodeInfo? = geminiNode
            while (target != null && !target.isClickable) target = target.parent
            assertTrue("Gemini satiri tiklanamadi", (target ?: geminiNode).performAction(AccessibilityNodeInfo.ACTION_CLICK))
            Thread.sleep(800)
            val setup = screenTexts()
            log.appendLine("GEMINI_KURULUM: " + setup.joinToString(" || "))
            assertTrue("Gemini anahtar alani yok: $setup", setup.any { it.contains("Gemini") && it.contains("yapılandırması") } && setup.any { it.contains("Sağlayıcı API anahtarı") } && setup.any { it.contains("kaydet", true) })
            log.appendLine("API_ANAHTARI_KONTROL: Gemini/Grok/OpenAI satirlari + sifreli anahtar alani PASS")
            back(); back()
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
