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

So the remaining failure was not simply the older unsafe route lookup.

## Root cause proved by preserved V4 evidence

`Screens.MainScreens` was an eager companion property:

`val MainScreens = listOf(Home, Search, ListenTogether, Library)`

The investigation showed JVM class initialization could read nested `Library.INSTANCE` before singleton assignment completed, permanently capturing a null in the eager list.

## Bounded correction

`val MainScreens: List<Screens> get() = listOf(Home, Search, ListenTogether, Library)`

This removed the stale null snapshot without changing routes, order or toolbar APIs.

## Exact historical evidence

Primary root-cause document:

`../01_WORKSPACE/V4/ACCEPTED/4.0.0_S023/documentation/PHASE7_SECOND_CRASH_ROOT_CAUSE.md`

Related package evidence:

- `../01_WORKSPACE/V4/PACKAGES/S026_4.1.0_PHASE7_RECOVERY/`
- `../01_WORKSPACE/V4/PACKAGES/S029_4.1.4_SURFACE_WINDOW_RECOVERY/`
- `../01_WORKSPACE/V4/PACKAGES/S030_4.1.5_MAINSCREENS_REVIEW/`

The readable case study is separate; exact technical artifacts remain in their historical Workspace locations.
