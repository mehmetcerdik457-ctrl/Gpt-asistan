package com.example.gptasistan

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** Synthetic wire receipts; no live server, model, APK install or Android key claim. */
class OwnerSourceTasksTest {
    private val sha = "a".repeat(64)
    private val source = "apps/owner.apk"
    private val request = "12b343e2-0252-4454-a0d6-088a8a5dff96"
    private fun acquisition() = JSONObject().put("contract", OmegaEnvelope.CONTRACT)
        .put("source_id", "apk_static_inventory.py").put("sha256", sha).put("status", "TESTED")
        .put("capability_id", "source.apk_structure.v1").put("reason", JSONObject.NULL)
    private fun task() = JSONObject().put("task_id", "b".repeat(32)).put("request_id", request)
        .put("command", "APK bileşenlerini incele").put("source_id", source).put("state", "COMPLETED")
        .put("capability_id", "source.apk_structure.v1").put("source_sha256", sha)
        .put("output", JSONObject().put("status", "ZIP_STRUCTURE_VERIFIED").put("dex_count", 2)
            .put("native_library_count", 0).put("native_abis", JSONArray()).put("signature_verified", false)
            .put("install_tested", false).put("model_inference_tested", false)).put("error", JSONObject.NULL).put("verified", true)
    private fun response(row: JSONObject = task()) = JSONObject().put("contract", OmegaEnvelope.CONTRACT).put("task", row)

    @Test fun acquisitionBindsRequestedSourceHashAndTestedCapability() {
        assertEquals("source.apk_structure.v1", OwnerSourceTasks.parseAcquisition(
            acquisition(), "apk_static_inventory.py", sha).capabilityId)
        for (bad in listOf(acquisition().put("source_id", "other.py"), acquisition().put("sha256", "b".repeat(64)),
            acquisition().put("status", "DEPLOYED"), acquisition().put("capability_id", JSONObject.NULL),
            acquisition().put("status", "ANALYZED"), acquisition().put("contract", "other"))) {
            assertThrows(IllegalArgumentException::class.java) {
                OwnerSourceTasks.parseAcquisition(bad, "apk_static_inventory.py", sha)
            }
        }
    }

    @Test fun taskCannotClaimCompletionWithoutProofOrSwapOriginalRequest() {
        assertTrue(OwnerSourceTasks.parseTaskResponse(response(), request, "APK bileşenlerini incele", source).verified)
        for (bad in listOf(task().put("request_id", "different"), task().put("source_id", "other.apk"),
            task().put("command", "delete"), task().put("verified", "true"), task().put("verified", false),
            task().put("source_sha256", JSONObject.NULL), task().put("output", JSONObject.NULL),
            task().put("state", "RUNNING"), task().put("error", "FAILED"))) {
            assertThrows(IllegalArgumentException::class.java) {
                OwnerSourceTasks.parseTaskResponse(response(bad), request, "APK bileşenlerini incele", source)
            }
        }
    }

    @Test fun outputMustBindActualInputAndKeepStaticAnalysisClaimsBounded() {
        val wrongOutput = task().apply { getJSONObject("output").put("signature_verified", true) }
        assertThrows(IllegalArgumentException::class.java) {
            OwnerSourceTasks.parseTaskResponse(response(wrongOutput), request, "APK bileşenlerini incele", source)
        }
        assertThrows(IllegalArgumentException::class.java) {
            OwnerSourceTasks.parseTaskResponse(response(), request, "APK bileşenlerini incele", source, "c".repeat(64))
        }
        val filter = task().put("command", "Eşleşen satırları bul").put("capability_id", "local.notes")
            .put("output", JSONObject().put("id", "local.notes").put("input_sha256", sha)
                .put("source_sha256", "d".repeat(64)).put("lines", JSONArray().put("KRAL note"))
                .put("truncated", false).put("external_actions", 0).put("provider_calls", 0))
        assertTrue(OwnerSourceTasks.parseTaskResponse(response(filter), request, "Eşleşen satırları bul", source).verified)
        filter.getJSONObject("output").put("input_sha256", "e".repeat(64))
        assertThrows(IllegalArgumentException::class.java) {
            OwnerSourceTasks.parseTaskResponse(response(filter), request, "Eşleşen satırları bul", source)
        }
    }

    @Test fun blockedReceiptRemainsVisibleWithoutSuccessAndDuplicateJobsAreRejected() {
        val blocked = task().put("state", "BLOCKED").put("verified", false).put("output", JSONObject.NULL)
            .put("capability_id", JSONObject.NULL).put("source_sha256", JSONObject.NULL).put("error", "CAPABILITY_UNAVAILABLE")
        assertFalse(OwnerSourceTasks.parseTaskResponse(response(blocked), request, "APK bileşenlerini incele", source).verified)
        val rows = JSONObject().put("contract", OmegaEnvelope.CONTRACT).put("tasks", JSONArray().put(blocked))
        assertEquals("BLOCKED", OwnerSourceTasks.parseTaskList(rows).single().state)
        rows.getJSONArray("tasks").put(blocked)
        assertThrows(IllegalArgumentException::class.java) { OwnerSourceTasks.parseTaskList(rows) }
    }

    @Test fun sourcePathsCannotEscapeOrContainSecretsAndListingIsNotAcquisition() {
        listOf("../app.apk", "/root/app.apk", "apps/../app.apk", "credentials.json", "secrets/app.apk", "app.pem",
            "a\\b.apk", "bad\n.apk").forEach { assertFalse(it, OwnerSourceInspection.validSourceId(it)) }
        val listing = JSONObject().put("contract", OmegaEnvelope.CONTRACT).put("read_only", true)
            .put("capability_status", "UNTESTED").put("integration_status", "NOT_CONNECTED").put("truncated", true)
            .put("sources", JSONArray().put(JSONObject().put("source_id", source).put("format_hint", "android_apk").put("size_bytes", 80)))
        assertTrue(OwnerSourceInspection.parseSourceList(listing).truncated)
        listing.put("capability_status", "ACTIVE")
        assertThrows(IllegalArgumentException::class.java) { OwnerSourceInspection.parseSourceList(listing) }
    }

    @Test fun newSignedPathsStayDistinctFromExistingExpertTaskContract() {
        assertNotEquals(OmegaEnvelope.TASKS, OmegaEnvelope.SOURCE_TASKS)
        val device = "a".repeat(64)
        val nonce = "b".repeat(48)
        val paths = listOf(OmegaEnvelope.SOURCES, OmegaEnvelope.SOURCE_ACQUISITION, OmegaEnvelope.SOURCE_TASKS)
        assertEquals(3, paths.map {
            OmegaEnvelope.canonical(it, "{}".toByteArray(), "1792537200", nonce, "Mehmet", device).toList()
        }.distinct().size)
        assertThrows(IllegalArgumentException::class.java) {
            OmegaEnvelope.canonical("/api/v1/owner/sources/shell", "{}".toByteArray(), "1792537200", nonce, "Mehmet", device)
        }
        OwnerGateway.clear()
        assertTrue(OwnerGateway.verifiedModels("https://owner.example", "Mehmet").isEmpty())
    }
}
