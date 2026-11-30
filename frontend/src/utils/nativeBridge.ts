/**
 * Safe Android WebView Native Bridge Interop Utilities — VCE Pali
 */

export interface AndroidBridgeInterface {
  isNativeApp?: () => boolean;
  getAppVersion?: () => string;
  showToast?: (message: string) => void;
  setSystemTheme?: (isDark: boolean) => void;
  printPage?: () => void;
  saveBase64File?: (base64Data: string, filename: string, mimeType: string) => void;
  openWhatsApp?: (rawPhone: string, rawMessage: string) => void;
  setSwipeRefreshEnabled?: (enabled: boolean) => void;
  vibrate?: (durationMs: number) => void;
  isSpeechRecognitionAvailable?: () => boolean;
  startSpeechRecognition?: (langCode: string) => void;
}

declare global {
  interface Window {
    AndroidBridge?: AndroidBridgeInterface;
    vceHandleNativeBack?: () => boolean;
    vceOnNativeSpeechResult?: (transcript: string | null, error: string | null) => void;
  }
}

export function isNativeAndroidApp(): boolean {
  if (typeof window === 'undefined') return false;
  return (
    typeof window.AndroidBridge !== 'undefined' ||
    navigator.userAgent.includes('VCE-Android-Native') ||
    window.location.search.includes('native=true') ||
    document.documentElement.classList.contains('is-native-app')
  );
}

/**
 * Triggers subtle native haptic feedback on Android devices (no-op on web).
 */
export function triggerNativeHaptic(durationMs: number = 12): void {
  try {
    window.AndroidBridge?.vibrate?.(durationMs);
  } catch {
    // Ignore outside Android WebView
  }
}

/**
 * Enables or disables SwipeRefreshLayout pull-to-refresh inside Android WebView.
 */
export function setNativeSwipeRefreshEnabled(enabled: boolean): void {
  try {
    window.AndroidBridge?.setSwipeRefreshEnabled?.(enabled);
  } catch {
    // Ignore outside Android WebView
  }
}

/**
 * Checks whether the Android native RecognizerIntent speech bridge is available.
 */
export function canUseNativeSpeechRecognition(): boolean {
  try {
    if (!window.AndroidBridge?.startSpeechRecognition) return false;
    if (typeof window.AndroidBridge.isSpeechRecognitionAvailable === 'function') {
      return Boolean(window.AndroidBridge.isSpeechRecognitionAvailable());
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * Launches Android RecognizerIntent speech-to-text and delivers transcript via window.vceOnNativeSpeechResult.
 */
export function startNativeSpeechRecognition(
  langCode: 'gu-IN' | 'en-IN',
  onResult: (transcript: string | null, error: string | null) => void
): boolean {
  try {
    if (!canUseNativeSpeechRecognition()) return false;
    window.vceOnNativeSpeechResult = (transcript, error) => {
      window.vceOnNativeSpeechResult = undefined;
      onResult(transcript, error);
    };
    window.AndroidBridge?.startSpeechRecognition?.(langCode);
    return true;
  } catch {
    window.vceOnNativeSpeechResult = undefined;
    return false;
  }
}
