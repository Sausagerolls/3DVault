plugins {
    id("com.android.application") version "9.5.3" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0" apply false
    id("org.jetbrains.kotlin.plugin.serialization") version "2.5.0" apply false
}

// Build output can live outside the repository, such as on an external drive, by setting
// VAULT_ANDROID_BUILD (see android/README.md).
System.getenv("VAULT_ANDROID_BUILD")?.let { root ->
    allprojects { layout.buildDirectory.set(file("$root/${project.name}")) }
}
