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
