# World upstream

`world/` is a pinned snapshot, not a branch that tracks upstream. `UPSTREAM.json` and `MANIFEST.sha256` are the machine-readable record; this file says the same for a reader.

| Field | Value |
|---|---|
| Source | LibreCorsa, https://github.com/KhazP/librecorsa |
| Pinned commit | `70b4bf7fb42e410c91782687f49af1bb3ae0161b` (2026-11-15T15:15:30+03:00) |
| Fetched | 2026-11-25 |
| Licence at the pin | MIT (Copyright (c) 2026 KhazP) |
| `LICENSE` SHA-256 | `9cd9d2689f1e611318bb0aa0e1715cf4236aada0a1c047b81c1ec3e54228289f` |
| Files copied | 682 |

Never take code from `59956f5` (2026-11-15T15:25:14+03:00) or later: upstream switched to AGPL-3.0 there. The pin is its direct parent.

## Left out of the snapshot

- docs
- .github
- README.md and other upstream Markdown except the licence and credit notices
- public/lc26
- public/press
- public/home
- public/branding
- public/cars/f12026/audio (author not named)
- public/cars/f12026/liveries (unlicensed livery)
- scripts/rwanda-official/assets
- scripts/cars/sources
- tool READMEs under scripts/ and cloudflare/

## Patched upstream files

None.

## Licence decision

Owner confirmed on 2026-11-25, with the owner's mentor, that the pinned commit is used as MIT; the owner handles all legal review.
