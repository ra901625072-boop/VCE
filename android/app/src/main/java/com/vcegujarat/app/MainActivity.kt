package com.vcegujarat.app

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.speech.RecognizerIntent
import android.view.View
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.ProgressBar
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import org.json.JSONObject
import java.io.File

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var swipeRefreshLayout: SwipeRefreshLayout
    private lateinit var progressBar: ProgressBar
    private lateinit var layoutErrorOverlay: View
    private lateinit var btnErrorRetry: Button

    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var pendingCameraUri: Uri? = null
    private var pendingFileChooserParams: WebChromeClient.FileChooserParams? = null
    private var pendingWebPermissionRequest: PermissionRequest? = null

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val callback = filePathCallback
        filePathCallback = null
        val cameraUri = pendingCameraUri
        pendingCameraUri = null

        if (callback == null) return@registerForActivityResult

        val results: Array<Uri>? = if (result.resultCode == Activity.RESULT_OK) {
            val data = result.data
            val clipData = data?.clipData
            val dataUri = data?.data
            val dataString = data?.dataString

            when {
                clipData != null -> Array(clipData.itemCount) { i -> clipData.getItemAt(i).uri }
                dataUri != null -> arrayOf(dataUri)
                dataString != null -> arrayOf(Uri.parse(dataString))
                cameraUri != null -> arrayOf(cameraUri)
                else -> null
            }
        } else {
            null
        }
        callback.onReceiveValue(results)
    }

    private val cameraPermissionForChooserLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        val callback = filePathCallback
        val params = pendingFileChooserParams
        pendingFileChooserParams = null
        if (callback != null) {
            launchFileChooserInternal(callback, params, includeCamera = granted)
        }
    }

    private val webPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        val request = pendingWebPermissionRequest
        pendingWebPermissionRequest = null
        request ?: return@registerForActivityResult

        val allowed = mutableListOf<String>()
        for (res in request.resources) {
            when (res) {
                PermissionRequest.RESOURCE_AUDIO_CAPTURE -> {
                    if (grants[Manifest.permission.RECORD_AUDIO] == true ||
                        hasPermission(Manifest.permission.RECORD_AUDIO)
                    ) {
                        allowed.add(res)
                    }
                }
                PermissionRequest.RESOURCE_VIDEO_CAPTURE -> {
                    if (grants[Manifest.permission.CAMERA] == true ||
                        hasPermission(Manifest.permission.CAMERA)
                    ) {
                        allowed.add(res)
                    }
                }
            }
        }

        if (allowed.isNotEmpty()) {
            request.grant(allowed.toTypedArray())
        } else {
            request.deny()
        }
    }

    private val speechLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val matches = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
            val transcript = matches?.firstOrNull()?.trim()
            if (!transcript.isNullOrEmpty()) {
                dispatchSpeechResultToWeb(transcript, null)
            } else {
                dispatchSpeechResultToWeb(null, "No speech detected. Please try again.")
            }
        } else {
            dispatchSpeechResultToWeb(null, null)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val contentRoot = findViewById<View>(android.R.id.content)
        ViewCompat.setOnApplyWindowInsetsListener(contentRoot) { v, windowInsets ->
            val insets = windowInsets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime()
            )
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            windowInsets
        }

        initViews()
        setupWebView()
        setupListeners()
        setupBackNavigation()

        loadServerUrl()
    }

    private fun initViews() {
        webView = findViewById(R.id.web_view)
        swipeRefreshLayout = findViewById(R.id.swipe_refresh_layout)
        progressBar = findViewById(R.id.page_progress_bar)
        layoutErrorOverlay = findViewById(R.id.layout_error_overlay)
        btnErrorRetry = layoutErrorOverlay.findViewById(R.id.btn_error_retry)

        swipeRefreshLayout.setColorSchemeColors(
            ContextCompat.getColor(this, R.color.accent),
            ContextCompat.getColor(this, R.color.revenue)
        )
        swipeRefreshLayout.setProgressBackgroundColorSchemeColor(
            ContextCompat.getColor(this, R.color.bg_surface_elevated)
        )
        swipeRefreshLayout.setOnChildScrollUpCallback { _, _ ->
            webView.scrollY > 0
        }
    }

    private fun setupWebView() {
        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.allowFileAccess = true
        settings.allowContentAccess = true
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        settings.setSupportZoom(true)
        settings.builtInZoomControls = false
        settings.displayZoomControls = false
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        settings.cacheMode = WebSettings.LOAD_DEFAULT
        settings.mediaPlaybackRequiresUserGesture = false

        val defaultUserAgent = settings.userAgentString
        settings.userAgentString = "$defaultUserAgent VCE-Android-Native/${BuildConfig.VERSION_NAME}"

        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true)

        val nativeBridge = VceNativeBridge(this, webView)
        webView.addJavascriptInterface(nativeBridge, "AndroidBridge")

        val downloadHandler = VceDownloadHandler(this)
        webView.setDownloadListener(downloadHandler)

        val webChromeClient = VceWebChromeClient(
            activity = this,
            progressBar = progressBar,
            onFileChooser = { callback, params ->
                handleShowFileChooser(callback, params)
            },
            onWebPermissionRequest = { request ->
                handleWebPermissionRequest(request)
            }
        )
        webView.webChromeClient = webChromeClient

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest?
            ): Boolean {
                val url = request?.url?.toString() ?: return false

                if (url.contains("/download/apk") || url.endsWith(".apk")) {
                    Toast.makeText(
                        this@MainActivity,
                        "You are already using the VCE Pali Android app (v${BuildConfig.VERSION_NAME})",
                        Toast.LENGTH_SHORT
                    ).show()
                    return true
                }

                if (url.startsWith("https://wa.me/") ||
                    url.startsWith("whatsapp://") ||
                    url.startsWith("https://api.whatsapp.com/")
                ) {
                    openWhatsAppUrl(url)
                    return true
                }

                if (url.startsWith("tel:") || url.startsWith("mailto:")) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        return true
                    } catch (_: Exception) {
                    }
                }

                return false
            }

            private fun injectNativeHooksScript(view: WebView?) {
                val script = """
                    (function() {
                        try {
                            document.documentElement.classList.add('is-native-app');

                            // Hide APK download and server config cards inside native app
                            var style = document.getElementById('native-hide-apk-style');
                            if (!style) {
                                style = document.createElement('style');
                                style.id = 'native-hide-apk-style';
                                style.textContent = '.apk-download-option, #card-apk-distribution, [href*="/download/apk"], [download*=".apk"], #card-cloud-hosting, #form-backend-config, [id*="backend-url"], .server-config-option { display: none !important; visibility: hidden !important; opacity: 0 !important; pointer-events: none !important; }';
                                (document.head || document.documentElement).appendChild(style);
                            }

                            // Bridge window.print() for Token Receipts, Daily Rojmel, and Reports
                            if (!window.__vceNativePrintPatched && window.AndroidBridge && window.AndroidBridge.printPage) {
                                window.__vceNativePrintPatched = true;
                                window.print = function() {
                                    window.AndroidBridge.printPage();
                                };
                            }

                            // Sync current Web UI theme with Android status/nav bars
                            if (window.AndroidBridge && window.AndroidBridge.setSystemTheme) {
                                var themeAttr = document.documentElement.getAttribute('data-theme');
                                window.AndroidBridge.setSystemTheme(themeAttr !== 'light');
                            }

                            // Disable SwipeRefreshLayout while any modal, drawer, or floating AI chat sheet is open
                            if (!window.__vceSwipeObserverAttached && window.AndroidBridge && window.AndroidBridge.setSwipeRefreshEnabled) {
                                window.__vceSwipeObserverAttached = true;
                                var updateSwipe = function() {
                                    var modalOpen = !!document.querySelector('.modal-backdrop, .mobile-drawer-scrim.open, [role="dialog"], .ai-fab-sheet.open');
                                    window.AndroidBridge.setSwipeRefreshEnabled(!modalOpen);
                                };
                                var observer = new MutationObserver(updateSwipe);
                                if (document.body) {
                                    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'role', 'aria-modal'] });
                                }
                                updateSwipe();
                            }
                        } catch(e) {}
                    })();
                """.trimIndent()
                view?.evaluateJavascript(script, null)
            }

            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                super.onPageStarted(view, url, favicon)
                setConnectionStatus(Status.CHECKING)
                injectNativeHooksScript(view)
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                swipeRefreshLayout.isRefreshing = false
                layoutErrorOverlay.visibility = View.GONE
                setConnectionStatus(Status.CONNECTED)
                injectNativeHooksScript(view)
                view?.settings?.cacheMode = WebSettings.LOAD_DEFAULT
            }

            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: WebResourceError?
            ) {
                super.onReceivedError(view, request, error)
                if (request?.isForMainFrame == true) {
                    swipeRefreshLayout.isRefreshing = false
                    setConnectionStatus(Status.DISCONNECTED)
                    showErrorOverlay()
                }
            }
        }
    }

    private fun openWhatsAppUrl(url: String) {
        val uri = Uri.parse(url)
        val candidates = listOf("com.whatsapp", "com.whatsapp.w4b")
        for (pkg in candidates) {
            try {
                val intent = Intent(Intent.ACTION_VIEW, uri).setPackage(pkg)
                if (intent.resolveActivity(packageManager) != null) {
                    startActivity(intent)
                    return
                }
            } catch (_: Exception) {
            }
        }
        try {
            startActivity(Intent(Intent.ACTION_VIEW, uri))
        } catch (_: Exception) {
            Toast.makeText(this, "WhatsApp is not installed on this device", Toast.LENGTH_SHORT).show()
        }
    }

    private fun hasPermission(permission: String): Boolean {
        return ContextCompat.checkSelfPermission(this, permission) == PackageManager.PERMISSION_GRANTED
    }

    private fun handleWebPermissionRequest(request: PermissionRequest) {
        val origin = request.origin?.toString()
        if (!NetworkUtils.isTrustedOrigin(origin)) {
            request.deny()
            return
        }

        val neededAndroidPermissions = mutableListOf<String>()
        val immediateGrants = mutableListOf<String>()

        for (res in request.resources) {
            when (res) {
                PermissionRequest.RESOURCE_AUDIO_CAPTURE -> {
                    if (hasPermission(Manifest.permission.RECORD_AUDIO)) {
                        immediateGrants.add(res)
                    } else {
                        neededAndroidPermissions.add(Manifest.permission.RECORD_AUDIO)
                    }
                }
                PermissionRequest.RESOURCE_VIDEO_CAPTURE -> {
                    if (hasPermission(Manifest.permission.CAMERA)) {
                        immediateGrants.add(res)
                    } else {
                        neededAndroidPermissions.add(Manifest.permission.CAMERA)
                    }
                }
            }
        }

        if (neededAndroidPermissions.isEmpty()) {
            if (immediateGrants.isNotEmpty()) {
                request.grant(immediateGrants.toTypedArray())
            } else {
                request.deny()
            }
        } else {
            pendingWebPermissionRequest = request
            webPermissionLauncher.launch(neededAndroidPermissions.toTypedArray())
        }
    }

    private fun handleShowFileChooser(
        callback: ValueCallback<Array<Uri>>?,
        params: WebChromeClient.FileChooserParams?
    ): Boolean {
        filePathCallback?.onReceiveValue(null)
        filePathCallback = callback

        val captureRequested = params?.isCaptureEnabled == true
        if (captureRequested && !hasPermission(Manifest.permission.CAMERA)) {
            pendingFileChooserParams = params
            cameraPermissionForChooserLauncher.launch(Manifest.permission.CAMERA)
            return true
        }

        return launchFileChooserInternal(callback, params, includeCamera = hasPermission(Manifest.permission.CAMERA))
    }

    private fun launchFileChooserInternal(
        callback: ValueCallback<Array<Uri>>?,
        params: WebChromeClient.FileChooserParams?,
        includeCamera: Boolean
    ): Boolean {
        val captureOnly = params?.isCaptureEnabled == true
        val acceptsImages = params?.acceptTypes?.any { it.contains("image") || it == "*/*" || it.isBlank() } ?: true

        var cameraIntent: Intent? = null
        if (includeCamera && acceptsImages) {
            val photoUri = createCameraImageUri()
            if (photoUri != null) {
                pendingCameraUri = photoUri
                cameraIntent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
                    putExtra(MediaStore.EXTRA_OUTPUT, photoUri)
                    addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
            }
        }

        val contentIntent = params?.createIntent() ?: Intent(Intent.ACTION_GET_CONTENT).apply {
            type = "*/*"
            addCategory(Intent.CATEGORY_OPENABLE)
        }
        if (params?.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
            contentIntent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        }

        val launchIntent = if (captureOnly && cameraIntent != null) {
            cameraIntent
        } else if (cameraIntent != null) {
            Intent(Intent.ACTION_CHOOSER).apply {
                putExtra(Intent.EXTRA_INTENT, contentIntent)
                putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(cameraIntent))
                putExtra(Intent.EXTRA_TITLE, "Select Image / PDF or Capture Photo")
            }
        } else {
            contentIntent
        }

        return try {
            fileChooserLauncher.launch(launchIntent)
            true
        } catch (e: Exception) {
            pendingCameraUri = null
            callback?.onReceiveValue(null)
            filePathCallback = null
            Toast.makeText(this, "Cannot open file chooser: ${e.message}", Toast.LENGTH_SHORT).show()
            false
        }
    }

    private fun createCameraImageUri(): Uri? {
        return try {
            val cacheDir = File(cacheDir, "camera_captures")
            if (!cacheDir.exists()) cacheDir.mkdirs()
            val imageFile = File(cacheDir, "VCE_Capture_${System.currentTimeMillis()}.jpg")
            FileProvider.getUriForFile(this, "${BuildConfig.APPLICATION_ID}.fileprovider", imageFile)
        } catch (_: Exception) {
            null
        }
    }

    private fun setupListeners() {
        swipeRefreshLayout.setOnRefreshListener {
            webView.clearCache(true)
            webView.settings.cacheMode = WebSettings.LOAD_NO_CACHE
            webView.reload()
        }

        btnErrorRetry.setOnClickListener {
            layoutErrorOverlay.visibility = View.GONE
            webView.clearCache(true)
            loadServerUrl()
        }
    }

    private fun setupBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (layoutErrorOverlay.visibility == View.VISIBLE) {
                    showExitDialog()
                    return
                }
                webView.evaluateJavascript("window.vceHandleNativeBack?.() === true") { result ->
                    if (result == "true") return@evaluateJavascript
                    if (webView.canGoBack()) {
                        webView.goBack()
                    } else {
                        showExitDialog()
                    }
                }
            }
        })
    }

    fun launchNativeSpeechRecognition(langCode: String) {
        val lang = if (langCode.isNotBlank()) langCode else "gu-IN"
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, lang)
            putExtra(
                RecognizerIntent.EXTRA_PROMPT,
                if (lang.startsWith("gu")) "ગુજરાતી અથવા English માં બોલો..." else "Speak ledger entry or question..."
            )
        }
        try {
            speechLauncher.launch(intent)
        } catch (_: Exception) {
            dispatchSpeechResultToWeb(null, "Native voice input is unavailable on this device.")
        }
    }

    private fun dispatchSpeechResultToWeb(transcript: String?, error: String?) {
        val safeTranscript = if (transcript != null) JSONObject.quote(transcript) else "null"
        val safeError = if (error != null) JSONObject.quote(error) else "null"
        runOnUiThread {
            webView.evaluateJavascript("window.vceOnNativeSpeechResult?.($safeTranscript, $safeError)", null)
        }
    }

    private fun showExitDialog() {
        AlertDialog.Builder(this)
            .setTitle("VCE Pali")
            .setMessage("Are you sure you want to close the e-Gram Workstation app?")
            .setPositiveButton("Close App") { _, _ -> finish() }
            .setNegativeButton("Stay", null)
            .show()
    }

    private fun loadServerUrl() {
        val serverUrl = NetworkUtils.getServerUrl(this)
        setConnectionStatus(Status.CHECKING)

        layoutErrorOverlay.visibility = View.GONE
        webView.loadUrl(serverUrl)

        NetworkUtils.checkServerHealth(serverUrl) { isSuccess, _, _ ->
            if (isSuccess) {
                setConnectionStatus(Status.CONNECTED)
            } else {
                setConnectionStatus(Status.DISCONNECTED)
            }
        }
    }

    private fun showErrorOverlay() {
        layoutErrorOverlay.visibility = View.VISIBLE
    }

    private enum class Status {
        CONNECTED, DISCONNECTED, CHECKING
    }

    private fun setConnectionStatus(status: Status) {
        val statusStr = when (status) {
            Status.CONNECTED -> "online"
            Status.DISCONNECTED -> "offline"
            Status.CHECKING -> "checking"
        }
        runOnUiThread {
            webView.evaluateJavascript("window.vceSetConnectionStatus?.('$statusStr')", null)
        }
    }
}
