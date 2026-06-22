# Add project specific ProGuard rules here.
# You can control the set of applied configuration files using the
# proguardFiles setting in build.gradle.
#
# For more details, see
#   http://developer.android.com/guide/developing/tools/proguard.html

# If your project uses WebView with JS, uncomment the following
# and specify the fully qualified class name to the JavaScript interface
# class:
#-keepclassmembers class fqcn.of.javascript.interface.for.webview {
#   public *;
#}

# Uncomment this to preserve the line number information for
# debugging stack traces.
#-keepattributes SourceFile,LineNumberTable

# If you keep the line number information, uncomment this to
# hide the original source file name.
#-renamesourcefileattribute SourceFile

# Closed-test R8 hardening.
# R8 obfuscates and shrinks release builds; it is not real encryption.
# Keep only Android framework entry-point names stable so manifest-driven
# activity/service startup remains reliable.
-keepattributes Signature,RuntimeVisibleAnnotations,RuntimeInvisibleAnnotations,InnerClasses,EnclosingMethod

-keepnames class com.example.myapplication.MainActivity
-keepnames class com.example.myapplication.OrderNotificationService
-keepnames class com.example.myapplication.OrderAccessibilityService
-keepnames class com.example.myapplication.TrackingService

-keepclassmembers enum * {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}
