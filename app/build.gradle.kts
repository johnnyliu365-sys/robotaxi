import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("keystore.properties")
if (keystorePropertiesFile.exists()) {
    keystorePropertiesFile.inputStream().use { keystoreProperties.load(it) }
}

val robotaxiReleaseApiBaseUrl = providers.gradleProperty("ROBOTAXI_RELEASE_API_BASE_URL")
    .orElse(providers.environmentVariable("ROBOTAXI_RELEASE_API_BASE_URL"))
    .orElse(providers.gradleProperty("ROBOTAXI_API_BASE_URL"))
    .orElse(providers.environmentVariable("ROBOTAXI_API_BASE_URL"))
    .orElse("https://api.rtx-helper.uk")
    .get()
    .trim()
    .trimEnd('/')

val robotaxiDebugApiBaseUrl = providers.gradleProperty("ROBOTAXI_DEBUG_API_BASE_URL")
    .orElse(providers.environmentVariable("ROBOTAXI_DEBUG_API_BASE_URL"))
    .orElse("https://dev-api.rtx-helper.uk")
    .get()
    .trim()
    .trimEnd('/')

val robotaxiApplicationId = providers.gradleProperty("ROBOTAXI_APPLICATION_ID")
    .orElse(providers.environmentVariable("ROBOTAXI_APPLICATION_ID"))
    .orElse("com.example.myapplication")
    .get()
    .trim()

val robotaxiAppLabel = providers.gradleProperty("ROBOTAXI_APP_LABEL")
    .orElse(providers.environmentVariable("ROBOTAXI_APP_LABEL"))
    .orElse("司機助手")
    .get()
    .trim()

val robotaxiNotificationServiceLabel = providers.gradleProperty("ROBOTAXI_NOTIFICATION_SERVICE_LABEL")
    .orElse(providers.environmentVariable("ROBOTAXI_NOTIFICATION_SERVICE_LABEL"))
    .orElse("$robotaxiAppLabel 通知監控")
    .get()
    .trim()

val robotaxiAccessibilityServiceLabel = providers.gradleProperty("ROBOTAXI_ACCESSIBILITY_SERVICE_LABEL")
    .orElse(providers.environmentVariable("ROBOTAXI_ACCESSIBILITY_SERVICE_LABEL"))
    .orElse("$robotaxiAppLabel 自動標記")
    .get()
    .trim()

val robotaxiReleaseSigning = providers.gradleProperty("ROBOTAXI_RELEASE_SIGNING")
    .orElse(providers.environmentVariable("ROBOTAXI_RELEASE_SIGNING"))
    .orElse("upload")
    .get()
    .trim()

android {
    namespace = "com.example.myapplication"
    compileSdk = 35

    defaultConfig {
        applicationId = robotaxiApplicationId
        minSdk = 24
        targetSdk = 34
        versionCode = 4
        versionName = "1.0.1-alpha03"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        manifestPlaceholders["robotaxiAppLabel"] = robotaxiAppLabel
        manifestPlaceholders["robotaxiNotificationServiceLabel"] = robotaxiNotificationServiceLabel
        manifestPlaceholders["robotaxiAccessibilityServiceLabel"] = robotaxiAccessibilityServiceLabel
    }

    signingConfigs {
        create("release") {
            val storeFilePath = keystoreProperties["storeFile"] as String?
            if (!storeFilePath.isNullOrBlank()) {
                storeFile = rootProject.file(storeFilePath)
                storePassword = keystoreProperties["storePassword"] as String?
                keyAlias = keystoreProperties["keyAlias"] as String?
                keyPassword = keystoreProperties["keyPassword"] as String?
            }
        }
    }

    buildTypes {
        release {
            signingConfig = if (robotaxiReleaseSigning.equals("debug", ignoreCase = true)) {
                signingConfigs.getByName("debug")
            } else {
                signingConfigs.getByName("release")
            }
            isDebuggable = false
            isMinifyEnabled = true
            isShrinkResources = true
            buildConfigField("String", "ROBOTAXI_API_BASE_URL", "\"$robotaxiReleaseApiBaseUrl\"")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
        debug {
            isMinifyEnabled = false
            buildConfigField("String", "ROBOTAXI_API_BASE_URL", "\"$robotaxiDebugApiBaseUrl\"")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    // 修正 Kotlin 編譯目標配置，使用最新的 compilerOptions DSL 解決棄用報錯
    tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_11)
        }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.android.gms:play-services-location:21.0.1")

    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    debugImplementation(libs.androidx.compose.ui.tooling)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
}
