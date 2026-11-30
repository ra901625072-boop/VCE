package com.vcegujarat.app

import android.app.DownloadManager
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.util.Base64
import android.webkit.CookieManager
import android.webkit.DownloadListener
import android.webkit.URLUtil
import android.widget.Toast
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

class VceDownloadHandler(private val context: Context) : DownloadListener {

    override fun onDownloadStart(
        url: String,
        userAgent: String,
        contentDisposition: String,
        mimetype: String,
        contentLength: Long
    ) {
        // Prevent re-downloading APK inside the native app itself
        if (url.contains("/download/apk") || url.endsWith(".apk")) {
            Toast.makeText(context, "You are already using the VCE Pali Android app", Toast.LENGTH_SHORT).show()
            return
        }

        // Handle data: URIs (e.g., ReportsPage Export CSV)
        if (url.startsWith("data:", ignoreCase = true)) {
            handleDataUriDownload(url, contentDisposition, mimetype)
            return
        }

        try {
            val filename = URLUtil.guessFileName(url, contentDisposition, mimetype)
            val request = DownloadManager.Request(Uri.parse(url))

            // Pass authentication cookies if present
            val cookies = CookieManager.getInstance().getCookie(url)
            if (cookies != null) {
                request.addRequestHeader("cookie", cookies)
            }
            request.addRequestHeader("User-Agent", userAgent)

            request.setDescription("VCE Pali Document")
            request.setTitle(filename)
            request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "VCE_Pali/$filename")

            val dm = context.getSystemService(Context.DOWNLOAD_SERVICE) as? DownloadManager
            dm?.enqueue(request)

            Toast.makeText(context, "Downloading $filename to Downloads folder…", Toast.LENGTH_SHORT).show()
        } catch (e: Exception) {
            Toast.makeText(context, "Download failed: ${e.message}", Toast.LENGTH_LONG).show()
        }
    }

    private fun handleDataUriDownload(dataUrl: String, contentDisposition: String, fallbackMime: String) {
        try {
            val commaIndex = dataUrl.indexOf(',')
            if (commaIndex == -1) {
                Toast.makeText(context, "Invalid export data", Toast.LENGTH_SHORT).show()
                return
            }

            val header = dataUrl.substring(5, commaIndex)
            val payload = dataUrl.substring(commaIndex + 1)
            val isBase64 = header.contains(";base64", ignoreCase = true)
            val parsedMime = header.substringBefore(";").ifBlank {
                fallbackMime.ifBlank { "text/csv" }
            }

            val bytes = if (isBase64) {
                Base64.decode(payload, Base64.DEFAULT)
            } else {
                URLDecoder.decode(payload, StandardCharsets.UTF_8.name())
                    .toByteArray(StandardCharsets.UTF_8)
            }

            val extension = when {
                parsedMime.contains("csv") -> "csv"
                parsedMime.contains("pdf") -> "pdf"
                parsedMime.contains("json") -> "json"
                else -> "txt"
            }

            val guessed = URLUtil.guessFileName("export.$extension", contentDisposition, parsedMime)
            val filename = if (guessed.isBlank() || guessed == "downloadfile.bin") {
                "VCE_Report_${System.currentTimeMillis()}.$extension"
            } else {
                guessed
            }

            VceNativeBridge.saveBytesToDownloads(context, bytes, filename, parsedMime)
        } catch (e: Exception) {
            Toast.makeText(context, "Export failed: ${e.message}", Toast.LENGTH_LONG).show()
        }
    }
}
