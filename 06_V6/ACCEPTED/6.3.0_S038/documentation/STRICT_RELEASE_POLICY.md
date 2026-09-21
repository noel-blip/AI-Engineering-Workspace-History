# Strict Release Policy — v6

A release is accepted only when all conditions below are true.

## Evidence gate

A real failure must have a bounded evidence set. Missing evidence produces an evidence request, not a patch.

## Consolidation gate

Workspace changes are delivered as one coherent release candidate. Phase-specific overlay chains are prohibited.

## Production-graph gate

The release must not contain unused legacy implementation, repair, or task-specific orchestration modules. The executable import graph must match the documented architecture.

## Manifest gate

Every managed release file is listed with byte length and SHA-256. Missing, modified, unexpected, or forbidden legacy files fail installation.

## Offline acceptance gate

The generic acceptance suite must pass from the candidate directory and from the installed directory. Tests must include success, fail-closed behavior, rollback, drift, scope, Git closure, analysis immutability, and installer rollback.

## Exact-replay gate

Before a release is called production-verified, the exact current request must be replayed through the real Windows command path, real project state, configured local models, actual Gradle command, expected artifact, and required grouped phone verification.

## Honesty gate

Offline acceptance proves mechanics only. It does not prove live model protocol, Android compilation, APK behavior, or device runtime.

## Rollback gate

The active `Agent` directory remains untouched until candidate prevalidation succeeds. A failed post-install validator restores the previous active directory.
