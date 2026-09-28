# New Android projects

V7 does not fabricate a Gradle wrapper, wrapper JAR, Android plugin configuration, or successful build.

A new app starts from a **real local Android Studio template** that already contains:

- `gradlew.bat` or `gradlew` and the associated wrapper files;
- settings/plugin configuration;
- an app module;
- `AndroidManifest.xml`;
- source and resources.

Initialize a separate Git project:

```bat
python main.py initialize-project ^
  --template-root C:\path\to\verified-empty-android-template ^
  --destination-root C:\path\to\new-app ^
  --project-id new-app
```

The command copies into an absent/empty destination, excludes generated build caches, initializes Git, and records that **build verification is still false**. Create a project profile with the exact wrapper/task/artifact/package contract, then run an engineering task. Only the normal build/APK gates can establish that the new app is buildable.
