# Parc Fermé target architecture

This target records the agreed boundaries for subsequent phases. It does not claim that future capabilities are already implemented.

```text
Site / Portal
  ├── Lab Workbench ── Rust control plane ── Lab Python runtime
  ├── World / Play ─── World simulation ──── HPC headless execution
  └── Pit Wall ─────── optional real-data service

Rust owns shared request/run/job metadata, contracts, provenance and artifact references.
Lab owns scientific functions and reduced-order computations.
World owns vehicle physics, interactive/headless simulation, exports and eventual replay.
HPC supplies scheduled compute; it does not define simulation semantics.
Each producer owns its source artifacts; the shared platform indexes immutable references and hashes.
```

## Boundaries

- Play remains an experience/mode inside World; replay will render recorded World state and will not invoke live physics to override the recorded trajectory.
- Interactive and headless World remain two execution modes of the same simulator. Shared model code is reused; configuration and results are checked through parity tests and manifests.
- Lab graph nodes are versioned, registered functions with explicit schemas, units and provenance. Only registered graphs/functions are executable through the platform.
- Rust is a control plane, not a physics engine, scientific solver, bulk-array transport, or second scheduler.
- HPC jobs return producer-owned artifacts and manifests. The platform stores run metadata and verified artifact references; large outputs are not copied through JSON APIs.
- Lab can generate and explore its own data without Pit Wall. Measured Pit Wall imports are opt-in and retain their original evidence class and ownership.
- Source labels remain distinct: `MEASURED`, `INFERRED`, `MODELLED`, `SYNTHETIC`, and `ASSUMED`; absence of evidence never upgrades a label.

## Evolution path

1. Phase 1 establishes one registered Lab graph, managed by Rust and visible in Lab.
2. Phase 2 proves one verified time-ordered World/HPC trajectory in the existing interactive game.
3. Phase 3 adds persistent driver preferences/history using World's existing settings and session boundaries.
4. Phase 4 expands the Lab registry, graph editing, datasets, visualization and local/HPC execution.
5. Phase 5 adds shared dataset lineage and cross-system comparison without changing system ownership.

Future phases must extend the current contracts compatibly or version them. Do not route simulation arrays through Rust or make Pit Wall a prerequisite for Lab/World operation.
