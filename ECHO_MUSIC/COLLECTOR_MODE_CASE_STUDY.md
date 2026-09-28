# Case study — Collector Mode / Online Home crash

This is one of the clearest examples of Echo Music driving Workspace maturation.

## Observable failure

During live Phase-7 verification, disabling Collector Mode could crash Echo Music.

The preserved second crash identified:

- `NullPointerException`
- non-null Kotlin parameter: `screen`
- `FloatingNavigationToolbar.ToolbarItemsContainer`
- `FloatingNavigationToolbar.kt:251`

## What earlier work had already ruled out

The current `MainActivity.kt` already guarded the older route dereference with:

`navigationItems.mapNotNull { it?.route }.toSet()`

That meant the remaining failure was not simply the older unsafe route lookup.

## Root cause proved by the preserved V4 evidence

`Screens.MainScreens` was an eager companion property:

`val MainScreens = listOf(Home, Search, ListenTogether, Library)`

The preserved investigation showed that JVM class initialization could read the nested `Library.INSTANCE` before its singleton assignment completed, permanently capturing a null in the eager list.

## Bounded correction

The correction changed the eager property into a computed getter:

`val MainScreens: List<Screens> get() = listOf(Home, Search, ListenTogether, Library)`

That removed the stale null snapshot without changing routes, order or toolbar APIs.

## Exact historical evidence

Primary root-cause document:

`../WORKSPACE/V4/ACCEPTED/4.0.0_S023/documentation/PHASE7_SECOND_CRASH_ROOT_CAUSE.md`

Related V4 package evidence includes:

- `../WORKSPACE/V4/PACKAGES/S026_4.1.0_PHASE7_RECOVERY/`
- `../WORKSPACE/V4/PACKAGES/S029_4.1.4_SURFACE_WINDOW_RECOVERY/`
- `../WORKSPACE/V4/PACKAGES/S030_4.1.5_MAINSCREENS_REVIEW/`

This case is kept as a readable guide; the exact technical artifacts remain in their historical Workspace locations.
