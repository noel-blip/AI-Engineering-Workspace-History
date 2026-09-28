# Echo Music Investigation Log

## 2026-07-19 — Phase 7 Second Runtime Crash

### Problem

Launching with Collector Mode enabled and disabling it live could crash while the floating navigation toolbar processed a non-null `screen` parameter.

### Runtime Evidence

Preserved Logcat recorded:

- `java.lang.NullPointerException`
- `Parameter specified as non-null is null`
- parameter `screen`
- `ToolbarItemsContainer(FloatingNavigationToolbar.kt:251)`

### Source Evidence

- `MainActivity.kt` already used `navigationItems.mapNotNull { it?.route }.toSet()`, which protected only route-set derivation.
- `Screens.MainScreens` was an eager companion list of nested `Screens` singleton objects.
- The eager snapshot could read a nested object `INSTANCE` before assignment during JVM class initialization and permanently retain a null list entry.

### Decision

Replace only the eager `MainScreens` property with:

```kotlin
val MainScreens: List<Screens>
    get() = listOf(Home, Search, ListenTogether, Library)
```

Do not modify `MainActivity.kt`, `FloatingNavigationToolbar.kt`, routes, ordering, dependencies, or unrelated source.

### Verification Evidence Available Before Final Closure

- The bounded `Screens.kt` change built successfully with `assembleArm64FossDebug`.
- APK SHA-256: `29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09`.
- Collector Mode disabled and re-enabled live without the crash.
- Anonymous Online Home loaded and local-first behavior returned.
- Embedded artwork, ordinary local playback, and Dolby EAC3-JOC regression checks passed.
- The successful-run Logcat contained no Echo Music fatal marker.
- Temporary phone settings were restored.

Final Evaluation, Learning, permanent documentation update, and Git closure remain part of the deterministic recovery cycle.

<!-- AI_WORKSPACE_MANAGED_START:CYCLE_20260720_134241_UTC_INVESTIGATION_LOG -->
# 2026-07-19 — Second Collector Mode Live-Disable Crash

Problem: launching with Collector Mode enabled and disabling it live could pass a null `screen` to `ToolbarItemsContainer` at `FloatingNavigationToolbar.kt:251`. The earlier route-set `mapNotNull` guard did not prevent the toolbar from receiving the null list item.

Evidence: preserved Logcat captured the exact `NullPointerException`, source inspection showed an eager `Screens.MainScreens` list, and a JVM initialization-cycle proof explained how `Library.INSTANCE` could be read before assignment.

Decision: make `MainScreens` a typed computed getter and prohibit changes to `MainActivity.kt`, `FloatingNavigationToolbar.kt`, route ordering, dependencies, or unrelated source.

Result: desktop verification and grouped device verification passed. Collector Mode disabled and re-enabled live, Online Home loaded anonymously, local-first navigation returned, and artwork, ordinary playback, and Dolby EAC3-JOC regressions passed. No app fatal marker was present in the successful-run Logcat.

Lesson: remove the initialization cycle at the source rather than adding downstream null filters that protect only one consumer.

Evaluation verdict: `GOAL_ACHIEVED`. All approved desktop and grouped runtime engineering tasks completed. The final source state passed semantic review, the explicit build succeeded, deterministic source/artifact/scope verification passed, and the approved device behavior and regression checks passed.

Verified lifecycle evidence:
- T001 / READ_SOURCE: Read and confirm the current source state of app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt. Evidence: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt | SHA-256 E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561 | 49 line(s)
- T002 / GIT_CHECKPOINT: Create a verified Git checkpoint before source changes. Evidence: Checkpoint ai-workspace/checkpoint/20260720-191155-before-execution; Commit b893ef0212829a03320b38a7a6dd9f67939c6531; Repository C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main
- T003 / CODE_REVIEW: Review the current source state against every approved behavior, API, privacy, and scope constraint. Evidence: Semantic code review: APPROVED; Review model: deterministic-main-screens-init-current-state-review; Review summary: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.
- T004 / BUILD: Run approved Gradle task(s): assembleArm64FossDebug Evidence: Gradle tasks: assembleArm64FossDebug; Exit code: 0; Build log: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Transient retry used: False; Artifact: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk | SHA-256 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09 | expected=True | updated=False
- T005 / VERIFY: Verify all approved desktop success criteria in one evidence pass. Evidence: Source exists: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: 1312 bytes; Source hash: app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt: E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561; Semantic post-implementation code review: The current Screens.kt source contains exactly one typed computed MainScreens getter, no eager snapshot, and preserves the approved Home, Search, ListenTogether, Library order.; Build log exists: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\builds\20260720-191156-assembleArm64FossDebug.log; Gradle build result: BUILD SUCCESSFUL; Artifact exists: C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main\app\build\outputs\apk\arm64Foss\debug\app-arm64-foss-debug.apk | 77486709 bytes; Artifact SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Artifact archive integrity: 1565 entries; APK structure: manifest=True, dex=True; Recorded generated artifacts allowed: app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk; Approved target files changed: No source change was required by the approved verification-only lifecycle.; No unintended repository files changed: Only approved source changes and recorded generated artifacts differ from the checkpoint.; Approved verification requirements recorded: 1 requirement(s): Desktop: review the one-property Screens.kt diff, run gradlew.bat assembleArm64FossDebug, verify the expected APK, SHA-256, archive integrity, manifest/dex, and repository scope.
- T006 / DEVICE_VERIFY: Run all approved device/runtime checks in one grouped phone block. Evidence: Revalidated device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260720-134241-254439-UTC-revalidated-device-report.json; Preserved Logcat: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt; Source device report: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-device-report.json; Current verified APK SHA-256: 29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09; Preserved Logcat fatal scan: PASS (C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-logcat.txt); Preserved package evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-package.txt; Preserved window evidence: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\device\20260719-114316-212174-UTC-window.txt; Temporary phone settings restoration: VERIFIED; ADB and phone state were not touched during evidence reuse.
<!-- AI_WORKSPACE_MANAGED_END:CYCLE_20260720_134241_UTC_INVESTIGATION_LOG -->
