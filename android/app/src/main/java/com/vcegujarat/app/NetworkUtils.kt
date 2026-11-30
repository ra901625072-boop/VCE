package com.vcegujarat.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

object NetworkUtils {
    private const val PREFS_NAME = "vce_settings"
    private const val KEY_SERVER_URL = "server_url"

    // Permanent Cloud Production URLs (Vercel Frontend + Railway Backend)
    const val DEFAULT_SERVER_URL = "https://vce-xi.vercel.app"
    const val DEFAULT_BACKEND_URL = "https://vce-pali-api-production.up.railway.app"

    private val executor = Executors.newSingleThreadExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())

    fun getServerUrl(context: Context? = null): String {
        context?.let { ctx ->
            try {
                val prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                if (prefs.contains(KEY_SERVER_URL)) {
                    prefs.edit().remove(KEY_SERVER_URL).apply()
                }
            } catch (_: Exception) {
            }
        }
        return DEFAULT_SERVER_URL
    }

    fun isTrustedOrigin(url: String?): Boolean {
        if (url.isNullOrBlank()) return false
        return url.startsWith(DEFAULT_SERVER_URL, ignoreCase = true) ||
            url.startsWith(DEFAULT_BACKEND_URL, ignoreCase = true)
    }

    fun isNetworkAvailable(context: Context): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return false
        val activeNetwork = cm.activeNetwork ?: return false
        val capabilities = cm.getNetworkCapabilities(activeNetwork) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    /**
     * Pings the FastAPI /api/health endpoint asynchronously.
     * Falls back to direct Railway backend health check if frontend proxy check fails.
     * callback receives: (isSuccess: Boolean, latencyMs: Long, message: String?)
     */
    fun checkServerHealth(serverBaseUrl: String, callback: (Boolean, Long, String?) -> Unit) {
        executor.execute {
            val primary = pingHealthEndpoint(serverBaseUrl)
            if (primary.first) {
                mainHandler.post { callback(primary.first, primary.second, primary.third) }
                return@execute
            }

            val fallback = if (!serverBaseUrl.equals(DEFAULT_BACKEND_URL, ignoreCase = true)) {
                pingHealthEndpoint(DEFAULT_BACKEND_URL)
            } else {
                primary
            }

            mainHandler.post {
                callback(fallback.first, fallback.second, fallback.third)
            }
        }
    }

    private fun pingHealthEndpoint(baseUrl: String): Triple<Boolean, Long, String?> {
        val startTime = System.currentTimeMillis()
        var connection: HttpURLConnection? = null
        var success = false
        var message: String? = null
        var latency: Long

        try {
            var target = baseUrl.trim()
            if (!target.startsWith("http://") && !target.startsWith("https://")) {
                target = "https://$target"
            }
            if (target.endsWith("/")) {
                target = target.substring(0, target.length - 1)
            }
            val healthUrl = URL("$target/api/health")

            connection = healthUrl.openConnection() as HttpURLConnection
            connection.connectTimeout = 12000
            connection.readTimeout = 12000
            connection.requestMethod = "GET"
            connection.setRequestProperty("Accept", "application/json")

            val responseCode = connection.responseCode
            latency = System.currentTimeMillis() - startTime

            if (responseCode in 200..299) {
                success = true
                message = "200 OK (${latency}ms)"
            } else {
                message = "HTTP $responseCode (${latency}ms)"
            }
        } catch (e: Exception) {
            latency = System.currentTimeMillis() - startTime
            message = e.localizedMessage ?: "Connection timed out"
        } finally {
            connection?.disconnect()
        }

        return Triple(success, latency, message)
    }
}
