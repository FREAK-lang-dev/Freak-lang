category: v4
---
V4 can build a V3-style script: `build_v4.py --script-root` (compiler root mode
`script`) runs the entry file's root statements and root `pilot`s as the
program, with no `task main`. Unlike `--bootstrap-root`, everything else stays
strict V4: imported modules keep declarations-only root scope, and std comes in
through `use`.
