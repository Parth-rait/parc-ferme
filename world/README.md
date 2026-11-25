# world/: the full-physics World (Track B)

This directory will hold the LibreCorsa fork at commit `70b4bf7`, the last MIT commit (D13). Until W0 it holds only this file; it is not a partial fork.

At W0 (root `PLAN.md`; [`../docs/WORLD_INTEGRATION.md`](../docs/WORLD_INTEGRATION.md)):

1. Fetch LibreCorsa at exactly `70b4bf7` and verify the full SHA, its `LICENSE` and every asset notice. Never take code from a later commit: upstream is AGPL-3.0 since 15 November 2026.
2. Keep only RISE Motordrome (CC BY-NC-SA 4.0) and the 2026 prototype body (CC BY 4.0, Qvist Designs), each with its notice. No other circuit and no livery folder.
3. With Node 22, before any patch:

   ```bash
   npm ci
   npm run verify
   ```

4. Run the headless RISE Motordrome race twice with the same seed, compare the outputs, and record full-physics races per minute.

Parc Fermé's changes go into a few new modules (race weekend, rules, exports, strategy hook); inherited files are patched only for an unavoidable hook. `npm run verify` stays green on every change. Nothing in `src/` imports this directory: Python reaches it through files and the allowlisted headless command (`src/parc/world`, W0). A read-only copy without `public/` is in `references/librecorsa-mit/`, for reading only.
