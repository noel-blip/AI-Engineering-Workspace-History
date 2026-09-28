# WorkspaceV7 R8 — ADB resilience repair

This is a **small transactional Workspace update** from the already-installed sealed R7 release.
It does not modify Echo Music source, the Qwen vision route, or Gate-5 navigation semantics.

## Exact defect repaired
The real autonomous Echo run proved two device-verifier defects:
1. The exact certified Echo APK was already installed, but the verifier reinstalled it anyway. The streamed install coincided with an ADB transport loss and blocked before autonomous navigation.
2. R7 did not recognize the real ADB wording `adb.exe: device 'SERIAL' not found` as a disconnect, so the existing exact-device reconnect machinery was not invoked for that form.

R8 makes the smallest safe correction:
- if package/version + installed APK SHA-256 already exactly match the sealed artifact, **skip reinstall**;
- recognize quoted-serial `device '…' not found` disconnects;
- if a genuinely required streamed install fails and a quick transport probe shows the exact device disappeared, wait for the same serial and retry the install once;
- preserve fail-closed exact-device selection, restoration, evidence, rollback, and all R7 vision/navigation behavior.

## Run
Keep Ollama running. The update itself does **not** require the phone.

```powershell
.\RUN_UPDATE.cmd
```

Only accept `GOAL_ACHIEVED=YES` and `R8 UPDATE LAUNCHER: PASS`.

After that, when you can leave the Poco untouched, run:

```powershell
.\RUN_RESUME_AUTONOMOUS_ECHO.cmd
```

That second launcher resumes the exact blocked autonomous Echo verification against the newly installed R8 release without rerunning the Workspace update.
