package com.example.gptasistan

import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OmegaStartupCatalogTest {
    private fun visibleText(view: View): List<String> {
        if (view.visibility != View.VISIBLE) return emptyList()
        return when (view) {
            is TextView -> listOf(view.text.toString())
            is ViewGroup -> (0 until view.childCount).flatMap { visibleText(view.getChildAt(it)) }
            else -> emptyList()
        }
    }

    @Test fun startupShowsAllPublicCatalogEntriesWithoutUnlocking() {
        assertEquals(8, OmegaModelCatalog.providers.size)
        assertEquals(12, OmegaAgentProfiles.all.size)
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val text = visibleText(activity.findViewById(android.R.id.content)).joinToString("\n")
                assertNotNull(activity.findViewById<View>(R.id.unlock_button))
                assertTrue(text.contains("OMEGA · Modeller ve Ajanlar"))
                assertTrue(text.contains("8 model · 12 ajan"))
                assertTrue(text.contains("Modeller · sağlayıcı kataloğu"))
                assertTrue(text.contains("Ajan Hub · danışman profilleri"))
                assertFalse(text.contains("Kilidi aç"))
                assertFalse(text.contains("cihaz kilidiyle aç"))
                assertFalse(text.contains("E-posta ile doğrula"))
                OmegaModelCatalog.providers.forEach { assertTrue("Missing provider: " + it.id, text.contains(it.title)) }
                OmegaAgentProfiles.all.forEach { assertTrue("Missing agent: " + it.id, text.contains(it.title)) }
            }
        }
    }
}
