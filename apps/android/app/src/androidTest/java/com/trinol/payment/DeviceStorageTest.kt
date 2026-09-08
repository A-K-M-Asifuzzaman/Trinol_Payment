package com.trinol.payment

import android.content.Context
import android.util.Base64
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.UUID
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DeviceStorageTest {
    @Test
    fun keystoreSignaturesAndEncryptedQueuePersist() = runBlocking {
        val publicKey =
            KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(DeviceKeys.publicKey()))
        val body = "{\"fixture\":true}".toByteArray()
        val signature = Base64.decode(DeviceKeys.sign(body), Base64.NO_WRAP)
        assertTrue(
            Signature.getInstance("SHA256withECDSA").run {
                initVerify(publicKey)
                update(body)
                verify(signature)
            }
        )
        assertFalse(
            Signature.getInstance("SHA256withECDSA").run {
                initVerify(publicKey)
                update("modified".toByteArray())
                verify(signature)
            }
        )
        val encrypted = QueueCipher.encrypt(String(body))
        assertFalse(encrypted.contains("fixture"))
        assertEquals(String(body), QueueCipher.decrypt(encrypted))
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "test-queue-" + UUID.randomUUID()
        val first = Room.databaseBuilder(context, QueueDatabase::class.java, name).build()
        val dao = first.events()
        val event = QueuedEvent(UUID.randomUUID().toString(), encrypted, System.currentTimeMillis())
        dao.insert(event)
        dao.insert(event)
        assertEquals(1, dao.pending().count { it.id == event.id })
        first.close()
        val reopened = Room.databaseBuilder(context, QueueDatabase::class.java, name).build()
        try {
            assertEquals(
                String(body),
                QueueCipher.decrypt(reopened.events().pending().single().body),
            )
            reopened.events().record(event.id, "SENT")
            assertTrue(reopened.events().pending().isEmpty())
        } finally {
            reopened.close()
            context.deleteDatabase(name)
        }
    }
}
