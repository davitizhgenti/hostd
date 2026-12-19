# 0005: nvidia-smi for the GPU rule; the budget counted by a script

**Context.** The plan named NVML (a Rust crate) and tokei.

**Decision.** `gpu.rs` asks `nvidia-smi` (NVML's own command line, in the
driver's package): no crate, no dynamic loading, and no NVIDIA card simply
means no compute jobs. `scripts/budget.py` counts code lines outside tests
(tokei counts in-file Rust tests as code) and checks the module rule in the
same pass.

**Cost.** One process per game launch (a few ms).
