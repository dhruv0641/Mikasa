# Execution plan

## M0 · Evidence before implementation

```text
M0-01 Windows inventory ─┐
M0-02 artifact review  ─┴─ M0-04 CPU control ─ M0-05 measured offload ─┐
M0-03 phone readiness ──────────────────────────────────────────────────┴─ M0-06 decision
```

Start with [M0-01](NEXT_TASK.md). The [ledger](docs/development/TASK_REGISTRY.md) defines owners, checks and acceptance. M0-02 and M0-03 can proceed independently when inputs are available. No paid resources, live private payloads or simultaneous GPU trials. Defer OCI provisioning. Record uncertain entitlements.

For M0-04 and M0-05 follow [kit instructions](reference/kit/README.md) and §16. Pin a reviewed llama.cpp build and model artifacts. Start with Qwen2.5-1.5B-Instruct Q4_K_M, then Qwen3.5-2B Q4_K_M non-thinking at 2048. Test 4B or a matching projector separately only if resources permit. Stop standalone bench before running a single-slot loopback server. Measure cold launches and sustained pressure. Verify output counts, negative cases and one versus four clients. No model-generated action is executable.

## Later

M1-01's budget-cap migration and M1-02's local reservation ledger are independent cost-safety foundations and may proceed while M0 hardware/device gates are blocked; they do not sign off M0 or M1. After M0 sign-off, split the remaining M1 work by policy and fake tool contracts, transactional persistence and fault tests. Integrate only after deterministic deny, stop and replay gates. M2 then verifies the offline alarm slice on real hardware. Expand only through the [roadmap](MASTER_ROADMAP.md) with independent acceptance at each stage.
