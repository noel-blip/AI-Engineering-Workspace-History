# Provider configuration

## Policy

- `selection` and `facts` are low-risk read/analysis roles.
- `decision`, `implementation`, and `review` are high-risk roles.
- A provider must have `high_risk_allowed: true` to receive a high-risk call.
- Independent review must return an actual model identity different from every implementation actual model.
- Missing credentials, quota, authentication, unapproved model identity, malformed JSON, and unavailable endpoints block or fall back without changing the engineering contract.
- Provider output never receives direct filesystem, Git, command, Gradle, APK, or ADB authority.

## OmniRoute

The example uses the local OpenAI-compatible base URL:

```text
http://localhost:20128/v1
```

Create an endpoint API key in OmniRoute and expose it as `OMNIROUTE_API_KEY`. Do not paste provider or OmniRoute keys into JSON files.

Replace every model placeholder with an exact ID that has passed a tiny structured-JSON test through the installed endpoint. Add that exact returned identity under `allowed_actual_models` for the relevant purpose. A routed alias such as `auto` is not sufficient for final high-risk acceptance unless the response reports a concrete actual model that matches the allowlist.

The Workspace does not assume that all free models are suitable for all roles. Configure purpose-specific fallback order. When no approved high-risk model remains, the task checkpoints and blocks instead of downgrading silently.

## Local Ollama

Local models are configured without credentials. The example permits the local model to receive sensitive source during low-risk evidence extraction, but does not authorize it for architecture, implementation, or review. Ollama must return the exact requested model identity.

## External process providers

An external provider command is a fixed argv array and must contain both `{request}` and `{response}` placeholders. V7 writes one JSON request file, expects one JSON response file, captures stdout/stderr/exit/timeout evidence, and never inserts provider output into shell syntax.

## Sensitive targets

A cloud adapter rejects a high-risk payload when it detects a likely API key/token/password/secret. Route that task to a trusted local provider, remove the secret from source first under a separate approved task, or exclude the file. V7 will not silently redact a target and write broken bytes.
