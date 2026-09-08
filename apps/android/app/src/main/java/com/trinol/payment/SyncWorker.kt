package com.trinol.payment

import android.content.Context
import androidx.work.*
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result =
        withContext(Dispatchers.IO) {
            val bridge = Bridge(applicationContext)
            if (bridge.deviceId.isEmpty()) return@withContext Result.success()
            val dao = QueueDatabase.get(applicationContext).events()
            try {
                bridge.syncClock()
                bridge.heartbeat(dao.depth())
                for (event in dao.pending()) {
                    try {
                        bridge.upload(QueueCipher.decrypt(event.body))
                        dao.record(event.id, "SENT")
                    } catch (failure: BridgeFailure) {
                        // Never discard an observation on a permanent error; leave it visible for
                        // review.
                        if (failure.status == 422 || failure.status == 403)
                            dao.record(event.id, "REVIEW")
                        else {
                            dao.record(event.id, "PENDING")
                            throw failure
                        }
                    }
                }
                dao.prune(System.currentTimeMillis() - TimeUnit.DAYS.toMillis(7))
                bridge.preferences.edit().putLong("last_upload", System.currentTimeMillis()).apply()
                if (dao.depth() > 0) Result.retry() else Result.success()
            } catch (failure: BridgeFailure) {
                bridge.preferences.edit().putString("last_error", failure.code).apply()
                if (failure.code == "DEVICE_REVOKED") Result.failure() else Result.retry()
            } catch (_: IOException) {
                bridge.preferences.edit().putString("last_error", "NETWORK_UNAVAILABLE").apply()
                Result.retry()
            } catch (_: java.security.GeneralSecurityException) {
                bridge.preferences.edit().putString("last_error", "DEVICE_KEY_UNAVAILABLE").apply()
                Result.failure()
            } catch (_: IllegalArgumentException) {
                bridge.preferences
                    .edit()
                    .putString("last_error", "CHECK_DEVICE_CONFIGURATION")
                    .apply()
                Result.failure()
            }
        }

    companion object {
        private val constraints =
            Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun schedule(context: Context) {
            val manager = WorkManager.getInstance(context)
            manager.enqueueUniqueWork(
                "sync-now",
                ExistingWorkPolicy.KEEP,
                OneTimeWorkRequestBuilder<SyncWorker>()
                    .setConstraints(constraints)
                    .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                    .build(),
            )
            manager.enqueueUniquePeriodicWork(
                "sync-periodic",
                ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
                    .setConstraints(constraints)
                    .build(),
            )
        }
    }
}
