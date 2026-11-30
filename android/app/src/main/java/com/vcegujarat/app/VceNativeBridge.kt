package com.vcegujarat.app

import android.app.Activity
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.print.PrintAttributes
import android.print.PrintManager
import android.provider.MediaStore
import android.speech.RecognizerIntent
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import java.io.File
import java.io.FileOutputStream
import java.net.URLEncoder

class VceNativeBridge(
    private val activity: Activity,
    private val webView: WebView
) {

    @JavascriptInterface
    fun isNativeApp(): Boolean = true

    @JavascriptInterface
    fun getAppVersion(): String = BuildConfig.VERSION_NAME

    @JavascriptInterface
    fun showToast(message: String) {
        activity.runOnUiThread {
            Toast.makeText(activity, message, Toast.LENGTH_SHORT).show()
        }
    }

    /**
     * Dynamically syncs Android status bar and navigation bar with Web UI theme (dark/light).
     */
    @JavascriptInterface
    fun setSystemTheme(isDark: Boolean) {
        activity.runOnUiThread {
            try {
                val window = activity.window
                val statusColor = ContextCompat.getColor(
                    activity,
                    if (isDark) R.color.bg_canvas else R.color.bg_canvas_light
                )
                val navColor = ContextCompat.getColor(
                    activity,
                    if (isDark) R.color.bg_surface else R.color.bg_surface_light
                )
                @Suppress("DEPRECATION")
                window.statusBarColor = statusColor
                @Suppress("DEPRECATION")
                window.navigationBarColor = navColor

                val insetsController = WindowCompat.getInsetsController(window, window.decorView)
                insetsController.isAppearanceLightStatusBars = !isDark
                insetsController.isAppearanceLightNavigationBars = !isDark
                activity.findViewById<android.view.View>(android.R.id.content)?.setBackgroundColor(statusColor)
                webView.setBackgroundColor(statusColor)
            } catch (_: Exception) {
            }
        }
    }

    /**
     * Bridges window.print() from Web UI (Token Receipts, Daily Rojmel, Reports) to Android PrintManager.
     */
    @JavascriptInterface
    fun printPage() {
        activity.runOnUiThread {
            try {
                val printManager = activity.getSystemService(Context.PRINT_SERVICE) as? PrintManager
                if (printManager == null) {
                    Toast.makeText(activity, "Print service unavailable on this device", Toast.LENGTH_SHORT).show()
                    return@runOnUiThread
                }
                val jobName = "VCE_Pali_Document_${System.currentTimeMillis()}"
                val printAdapter = webView.createPrintDocumentAdapter(jobName)
                printManager.print(
                    jobName,
                    printAdapter,
                    PrintAttributes.Builder().build()
                )
            } catch (e: Exception) {
                Toast.makeText(activity, "Could not open print dialog: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    /**
     * Saves Base64-encoded exports (CSV/PDF) to Downloads/VCE_Pali/.
     */
    @JavascriptInterface
    fun saveBase64File(base64Data: String, filename: String, mimeType: String) {
        activity.runOnUiThread {
            try {
                val cleanBase64 = if (base64Data.contains(",")) {
                    base64Data.substringAfter(",")
                } else {
                    base64Data
                }
                val bytes = Base64.decode(cleanBase64, Base64.DEFAULT)
                val safeName = filename.replace(Regex("[^a-zA-Z0-9._-]"), "_")
                saveBytesToDownloads(activity, bytes, safeName, mimeType)
            } catch (e: Exception) {
                Toast.makeText(activity, "Export failed: ${e.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    /**
     * Natively opens WhatsApp (or WhatsApp Business) with pre-filled text for citizen Udhar reminders.
     */
    @JavascriptInterface
    fun openWhatsApp(rawPhone: String, rawMessage: String) {
        activity.runOnUiThread {
            try {
                var phone = rawPhone.replace(Regex("[^0-9]"), "")
                if (phone.length == 10) {
                    phone = "91$phone"
                }
                val encodedMessage = URLEncoder.encode(rawMessage, "UTF-8")
                val uri = Uri.parse("https://api.whatsapp.com/send?phone=$phone&text=$encodedMessage")

                val pm = activity.packageManager
                val candidates = listOf("com.whatsapp", "com.whatsapp.w4b")
                for (pkg in candidates) {
                    val intent = Intent(Intent.ACTION_VIEW, uri).setPackage(pkg)
                    if (intent.resolveActivity(pm) != null) {
                        activity.startActivity(intent)
                        return@runOnUiThread
                    }
                }
                activity.startActivity(Intent(Intent.ACTION_VIEW, uri))
            } catch (e: Exception) {
                Toast.makeText(activity, "Could not open WhatsApp: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    @JavascriptInterface
    fun setSwipeRefreshEnabled(enabled: Boolean) {
        activity.runOnUiThread {
            try {
                val swipeRefresh = activity.findViewById<SwipeRefreshLayout>(R.id.swipe_refresh_layout)
                swipeRefresh?.isEnabled = enabled
            } catch (_: Exception) {
            }
        }
    }

    @JavascriptInterface
    fun vibrate(durationMs: Long) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val vibratorManager = activity.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager
                vibratorManager?.defaultVibrator?.vibrate(
                    VibrationEffect.createOneShot(durationMs, VibrationEffect.DEFAULT_AMPLITUDE)
                )
            } else {
                @Suppress("DEPRECATION")
                val vibrator = activity.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                @Suppress("DEPRECATION")
                vibrator?.vibrate(durationMs)
            }
        } catch (_: Exception) {
        }
    }

    /**
     * Checks if Android device has a speech recognition service for RecognizerIntent.
     */
    @JavascriptInterface
    fun isSpeechRecognitionAvailable(): Boolean {
        return try {
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            intent.resolveActivity(activity.packageManager) != null
        } catch (_: Exception) {
            false
        }
    }

    /**
     * Launches native Android RecognizerIntent speech-to-text for Gujarati/English dictation.
     */
    @JavascriptInterface
    fun startSpeechRecognition(langCode: String) {
        if (activity is MainActivity) {
            activity.runOnUiThread {
                activity.launchNativeSpeechRecognition(langCode)
            }
        }
    }

    companion object {
        fun saveBytesToDownloads(context: Context, bytes: ByteArray, filename: String, mimeType: String) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, filename)
                    put(MediaStore.Downloads.MIME_TYPE, mimeType)
                    put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/VCE_Pali")
                }
                val resolver = context.contentResolver
                val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                    ?: throw IllegalStateException("Unable to create download entry")
                resolver.openOutputStream(uri)?.use { out ->
                    out.write(bytes)
                } ?: throw IllegalStateException("Unable to open output stream")
            } else {
                @Suppress("DEPRECATION")
                val downloadsDir = File(
                    Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                    "VCE_Pali"
                )
                if (!downloadsDir.exists()) downloadsDir.mkdirs()
                val outFile = File(downloadsDir, filename)
                FileOutputStream(outFile).use { out ->
                    out.write(bytes)
                }
            }
            Toast.makeText(context, "Saved $filename to Downloads/VCE_Pali", Toast.LENGTH_LONG).show()
        }
    }
}
