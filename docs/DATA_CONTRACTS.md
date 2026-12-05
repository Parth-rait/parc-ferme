# Parc Fermé data contracts and ownership

## Ownership and identity

| Record/data | Authority | Identity/reference |
|---|---|---|
| Lab model/function/graph definitions | Lab registry | function ID + version; graph ID + version |
| Lab execution lifecycle | Rust platform | platform run ID and job ID |
| Lab input/output bytes | producing Lab/World source | immutable relative artifact reference plus SHA-256 |
| World simulation and exports | World | World run ID/manifest and export contract |
| Slurm execution state | HPC scheduler | Slurm job ID, linked as an external reference |
| Measured telemetry | Pit Wall/published source | source-owned dataset ID and provenance; optional to Lab |
| Historical archive index | source result tree | source path copied into read-only catalog entries |

## Phase 1 graph contract

The catalog schema is `parc.lab.graph_catalog/1`; the graph is `world_ggv_to_qss@1`. Function IDs and versions are explicit. The graph accepts only two enumerated parameter choices (`top_knot_policy`, `integrator`) and two catalog-pinned JSON inputs. The platform derives SHA-256 and size from bytes under the repository root; clients submit the returned immutable references, never a path they choose.

Input fixture units and evidence classes are declared in the graph catalog. The World GGV fixture is `MODELLED`; the track line is `SYNTHETIC`. The QSS result reports lap time in seconds, speed in m/s, lateral acceleration in m/s², and dimensionless convergence/utilisation diagnostics. All values are Lab model outputs, not measured data.

The platform request and run manifest use the frozen schemas under `contracts/platform/v1/`. Provenance records evidence labels and caveats. Artifact metadata includes a stable artifact ID, media type, relative source path, byte size and SHA-256. Artifact bytes are fetched only through the registered artifact ID, and the platform verifies their checksum.

## Versioning rules

- Changing graph parameters, node/function semantics, units, or output shape requires a graph/function version change and compatible schema updates.
- A producer never rewrites an artifact at a registered path; retries get a distinct run-scoped output location.
- Run IDs identify executions, not datasets. Reproducibility is obtained from the saved request plus source/configuration hashes, input references, code revision and runtime dependency lock.
- SQLite stores control-plane metadata for this local-first v1. Large traces stay in producer-owned files/object storage and are referenced by hash.
- Historical result-catalog entries do not silently become platform runs or curated datasets.
