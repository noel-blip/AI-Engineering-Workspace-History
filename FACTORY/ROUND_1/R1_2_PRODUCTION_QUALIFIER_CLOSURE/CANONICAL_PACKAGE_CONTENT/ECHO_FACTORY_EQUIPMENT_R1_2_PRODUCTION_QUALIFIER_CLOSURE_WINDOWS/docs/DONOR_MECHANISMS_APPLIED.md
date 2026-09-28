# Donor mechanisms applied in R1.2

R1.2 borrows **mechanisms**, not whole frameworks.

- **SWE-agent ACI principle:** keep the action interface small, explicit and mechanically bounded; tool failures return concrete feedback instead of expanding the tool surface.
- **Aider-style context discipline:** do not flood the model with the whole repository/context by default; use staged/progressive evidence and raise context only when justified.
- **Pi / Cline delegation lessons:** isolate work in fresh task sandboxes, normalize model-native tool protocols, preserve durable traces, and never confuse a child/tool protocol mismatch with reasoning failure.
- **Clawd-style runtime discipline:** observe long-running turns continuously and intervene on pathological execution rather than waiting blindly for a hard timeout.
- **Superpowers / spec-driven development:** explicit requirements are authoritative; hidden tests may cover unseen inputs but must not hide business requirements.
- **Claude Code / Qwen Code orchestration lessons:** task identity, ownership/state, explicit role gates, independent verification and deterministic state transitions belong outside the model.
- **WorkspaceV7 discipline:** evidence first, smallest safe changes, hard regression gates, rollback/checkpointing, and no self-certified PASS without receipts.

These are architectural principles. R1.2 does not vendor or copy an external agent product into the Factory.
