plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.mikasa.client"
    // Pinned to locally cached Android SDK 34 / build-tools 34.0.0.
    // Re-verify targetSdk against physical OnePlus 12 OxygenOS / Android 17 build before release.
    compileSdk = 34
    buildToolsVersion = "34.0.0"

    defaultConfig {
        applicationId = "com.mikasa.client"
        minSdk = 29
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0-scaffold"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            // Signing key must be provisioned locally outside VCS; never commit keys.
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    // Intentionally dependency-minimal scaffold: core state machine, offline alarm logic,
    // and API contract models use only the Kotlin standard library and JDK java.time/UUID/SSL APIs.
    // Add Compose, AndroidX, SQLCipher, and TLS/JSON dependencies only after license,
    // version, and checksum pinning.
    testImplementation("junit:junit:4.13.2")
}
