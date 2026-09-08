package com.trinol.payment

import android.content.Context
import androidx.room.*
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "upload_queue")
data class QueuedEvent(
    @PrimaryKey val id: String,
    val body: String,
    val createdAt: Long,
    val state: String = "PENDING",
    val attempts: Int = 0,
)

@Dao
interface EventDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE) suspend fun insert(event: QueuedEvent)

    @Query("SELECT * FROM upload_queue WHERE state = 'PENDING' ORDER BY createdAt LIMIT 25")
    suspend fun pending(): List<QueuedEvent>

    @Query("SELECT COUNT(*) FROM upload_queue WHERE state = 'PENDING'") suspend fun depth(): Int

    @Query("SELECT COUNT(*) FROM upload_queue WHERE state = 'PENDING'")
    fun observeDepth(): Flow<Int>

    @Query("SELECT * FROM upload_queue ORDER BY createdAt DESC LIMIT 100")
    fun recent(): Flow<List<QueuedEvent>>

    @Query(
        "UPDATE upload_queue SET state = :state, attempts = attempts + 1, body = CASE WHEN :state = 'SENT' THEN '' ELSE body END WHERE id = :id"
    )
    suspend fun record(id: String, state: String)

    @Query("DELETE FROM upload_queue WHERE state = 'SENT' AND createdAt < :cutoff")
    suspend fun prune(cutoff: Long)
}

@Database(entities = [QueuedEvent::class], version = 1, exportSchema = true)
abstract class QueueDatabase : RoomDatabase() {
    abstract fun events(): EventDao

    companion object {
        @Volatile private var instance: QueueDatabase? = null

        fun get(context: Context): QueueDatabase =
            instance
                ?: synchronized(this) {
                    instance
                        ?: Room.databaseBuilder(
                                context.applicationContext,
                                QueueDatabase::class.java,
                                "trinol-queue",
                            )
                            .build()
                            .also { instance = it }
                }
    }
}
