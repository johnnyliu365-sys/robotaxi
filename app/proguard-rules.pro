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
-renamesourcefileattribute X
-keepattributes Signature,InnerClasses,EnclosingMethod

-keepnames class com.example.myapplication.A0
-keepnames class com.example.myapplication.A1
-keepnames class com.example.myapplication.A2
-keepnames class com.example.myapplication.A3

# Release builds must not carry local diagnostic log strings into DEX.
# Server audit packets are sent through OrderRepository.sendLogToServer and are
# intentionally not stripped here because backend runtime parsing depends on them.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
    public static int w(...);
    public static int e(...);
    public static int wtf(...);
    public static boolean isLoggable(...);
}
