package io.github.kavindajayathilake.clipbridge

import android.annotation.SuppressLint
import java.io.ByteArrayInputStream
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager
import java.security.KeyStore
import javax.net.ssl.TrustManagerFactory

object Trust {
    /** Parses a PEM certificate and checks that it is a CA certificate. */
    fun parseCa(pem: String): X509Certificate {
        val cert = CertificateFactory.getInstance("X.509")
            .generateCertificate(ByteArrayInputStream(pem.toByteArray())) as X509Certificate
        if (cert.basicConstraints < 0) throw Exception("That is not a CA certificate")
        return cert
    }

    @Volatile private var pinnedContext: SSLContext? = null
    @Volatile private var pinnedManager: X509TrustManager? = null

    /** Trust exactly this CA (and nothing else), or forget it when pem is null. */
    fun setCa(pem: String?) {
        if (pem == null) {
            pinnedContext = null
            pinnedManager = null
            return
        }
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("clipbridge-ca", parseCa(pem))
        }
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(store)
        val manager = factory.trustManagers.filterIsInstance<X509TrustManager>().first()
        pinnedManager = manager
        pinnedContext = SSLContext.getInstance("TLS").apply {
            init(null, arrayOf<TrustManager>(manager), null)
        }
    }

    fun pinnedContext(): SSLContext? = pinnedContext
    fun pinnedTrustManager(): X509TrustManager? = pinnedManager

    /** SHA-256 of the certificate as AB:CD:... (same format as server/pair.py). */
    fun fingerprint(pem: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(parseCa(pem).encoded)
        return digest.joinToString(":") { "%02X".format(it) }
    }

    // Accepts any certificate. Used ONLY to download the CA's public certificate,
    // whose authenticity the user then checks by comparing fingerprints.
    // Never send a token or a pairing code over a connection made with this.
    @SuppressLint("CustomX509TrustManager", "TrustAllX509TrustManager")
    private val trustAll = object : X509TrustManager {
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {}
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {}
        override fun getAcceptedIssuers(): Array<X509Certificate> = arrayOf()
    }

    fun insecureContext(): SSLContext =
        SSLContext.getInstance("TLS").apply {
            init(null, arrayOf<TrustManager>(trustAll), null)
        }
}