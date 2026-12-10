package com.example.gptasistan

import android.os.Handler
import android.os.Looper
import androidx.lifecycle.LiveData
import androidx.lifecycle.MutableLiveData
import androidx.lifecycle.ViewModel
import java.util.UUID
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException

/** One retained, explicit Owner request at a time. No model API or automatic retry. */
class SourceSession internal constructor(
    private val worker: ExecutorService,
    private val perform: (Request) -> Result
) : ViewModel() {
    constructor() : this(Executors.newSingleThreadExecutor(), ::execute)

    data class Request(val base: String, val owner: String, val action: String,
                       val sourceId: String = "", val sha256: String = "", val command: String = "",
                       val requestId: String = UUID.randomUUID().toString())
    sealed class Result {
        data class Sources(val value: OwnerSourceInspection.SourceList) : Result()
        data class Evidence(val value: OwnerSourceInspection.Evidence) : Result()
        data class Acquisition(val value: OwnerSourceTasks.Acquisition) : Result()
        data class Task(val value: OwnerSourceTasks.Task) : Result()
        data class Jobs(val value: List<OwnerSourceTasks.Task>) : Result()
    }
    data class State(val busy: Boolean = false, val result: Result? = null,
                     val error: Boolean = false, val sequence: Long = 0)
    private val main = Handler(Looper.getMainLooper())
    private val mutableState = MutableLiveData(State())
    val state: LiveData<State> = mutableState
    var selectedSource: String? = null
        private set
    private var selectedSha: String? = null
    private var selectedScope: Pair<String, String>? = null
    private var lastRequest: Request? = null
    private var cleared = false
    private var sequence = 0L

    /** New explicit work. Retry uses this exact accepted request ID/body. */
    fun submit(request: Request): Boolean {
        check(Looper.myLooper() == Looper.getMainLooper())
        if (cleared || mutableState.value?.busy == true || worker.isShutdown) return false
        require(OwnerGateway.validBase(request.base) && OmegaEnvelope.validOwner(request.owner))
        lastRequest = request
        mutableState.value = State(busy = true, sequence = sequence)
        try {
            worker.execute {
                val result = try { perform(request) } catch (_: Exception) { null }
                main.post {
                    if (!cleared) {
                        if (result is Result.Evidence) {
                            selectedSource = result.value.sourceId
                            selectedSha = result.value.sha256
                            selectedScope = request.base to request.owner
                        }
                        sequence++
                        mutableState.value = State(result = result, error = result == null, sequence = sequence)
                    }
                }
            }
        } catch (_: RejectedExecutionException) {
            sequence++
            mutableState.value = State(error = true, sequence = sequence)
        }
        return true
    }

    fun retry(base: String, owner: String): Boolean {
        val request = lastRequest ?: return false
        // A failed result cannot be resent to a different identity or server.
        if (request.base != base || request.owner != owner) return false
        return submit(request)
    }

    fun selectedSourceFor(base: String, owner: String): String? =
        if (selectedScope == (base to owner)) selectedSource else null

    fun selectedShaFor(base: String, owner: String): String? =
        if (selectedScope == (base to owner)) selectedSha else null

    fun matchesConnection(base: String, owner: String): Boolean =
        lastRequest?.let { it.base == base && it.owner == owner } ?: false

    fun clearSelection() { selectedSource = null; selectedScope = null; selectedSha = null }

    override fun onCleared() {
        cleared = true
        worker.shutdown() // Accepted read-only work can finish; no Activity is captured.
        super.onCleared()
    }

    companion object {
        private fun execute(request: Request): Result = when (request.action) {
            "list" -> Result.Sources(OwnerSourceInspection.listAvailable(request.base, request.owner))
            "inspect" -> Result.Evidence(OwnerSourceInspection.inspect(request.base, request.owner, request.sourceId))
            "acquire" -> Result.Acquisition(OwnerSourceTasks.parseAcquisition(
                OwnerGateway.acquireSource(request.base, request.owner, request.sourceId, request.sha256, request.requestId),
                request.sourceId, request.sha256))
            "run" -> Result.Task(OwnerSourceTasks.parseTaskResponse(
                OwnerGateway.runSourceTask(request.base, request.owner, request.command, request.sourceId, request.requestId),
                request.requestId, request.command, request.sourceId, request.sha256.takeIf { it.isNotBlank() }))
            "jobs" -> Result.Jobs(OwnerSourceTasks.parseTaskList(OwnerGateway.sourceTasks(request.base, request.owner)))
            else -> throw IllegalArgumentException("SOURCE_ACTION_DENIED")
        }
    }
}
