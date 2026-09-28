# Phase 7 Second Crash — Root-Cause Evidence

## Captured runtime evidence

The current guarded APK still crashed while Collector Mode was disabled live:

- `NullPointerException`
- Kotlin non-null parameter: `screen`
- `FloatingNavigationToolbar.ToolbarItemsContainer`
- `FloatingNavigationToolbar.kt:251`

The current `MainActivity.kt` already contains `navigationItems.mapNotNull { it?.route }.toSet()`. Therefore the older line-627 dereference was guarded, but a null `Screens` object still existed in the navigation list and reached the toolbar.

## Source evidence

`Screens.MainScreens` is an eager companion property:

```kotlin
val MainScreens = listOf(Home, Search, ListenTogether, Library)
```

`Screens.Library` is a nested singleton subclass of `Screens`. JVM class initialization initializes the superclass before completing subclass singleton initialization. During `Screens` companion initialization, the eager list reads `Library.INSTANCE` while that field can still hold its default null value. The eager list permanently snapshots that null.

## Independent deterministic proof

The v4 machine preflight compiles and runs a Java reproducer that proves:

1. an eager superclass static array reading a nested subclass `INSTANCE` captures null;
2. the nested subclass singleton later becomes non-null;
3. a computed getter creates a non-null list after singleton initialization.

The supplied Echo APK's DEX was also inspected during release engineering: `Screens.<clinit>` constructs the eager four-entry array and reads `Screens$Library.INSTANCE`; `Screens$Library.<clinit>` assigns `INSTANCE` only after superclass initialization.

## Bounded correction

```kotlin
val MainScreens: List<Screens>
    get() = listOf(Home, Search, ListenTogether, Library)
```

This removes the eager snapshot without changing routes, order, navigation behavior, or toolbar APIs. Runtime success remains unverified until the grouped phone gate passes.
