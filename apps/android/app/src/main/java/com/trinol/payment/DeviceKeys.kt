package com.trinol.payment

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Signature
import java.security.spec.ECGenParameterSpec

object DeviceKeys {
    private const val alias = "trinol-device-v1"

    private fun store(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    @Synchronized
    fun publicKey(): ByteArray {
        if (!store().containsAlias(alias)) {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
                .apply {
                    initialize(
                        KeyGenParameterSpec.Builder(
                                alias,
                                KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY,
                            )
                            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                            .setDigests(KeyProperties.DIGEST_SHA256)
                            .build()
                    )
                }
                .generateKeyPair()
        }
        return store().getCertificate(alias).publicKey.encoded
    }

    fun sign(bytes: ByteArray): String =
        Signature.getInstance("SHA256withECDSA").run {
            initSign(store().getKey(alias, null) as java.security.PrivateKey)
            update(bytes)
            Base64.encodeToString(sign(), Base64.NO_WRAP)
        }
}
