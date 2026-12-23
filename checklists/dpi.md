# DPI-C / C++ Reference Model Checklist

Shared Layer 4 checklist used by `dv-dev` and `dv-review`. Load on demand when modifying `.c`/`.cc`/`.cpp`/`.h` DPI sources, SV `import "DPI-C"` declarations, or Bazel `sv_lib` targets.

## 1. SV ↔ C ABI & Data Types
- [ ] SV `import "DPI-C"` / `export "DPI-C"` signatures match C prototypes exactly (`svBitVecVal`, `svLogicVecVal`, `int unsigned` vs `uint32_t`, `longint` vs `int64_t`).
- [ ] Packed vector widths and word counts match `(width + 31) / 32`; unused high bits in the top word are masked cleanly.
- [ ] 4-state `logic` (`aval`/`bval`) vs 2-state `bit` marshaling is explicit — X/Z inputs are detected or rejected rather than silently treated as 0.
- [ ] `pure` / `context` qualifiers are accurate (`pure` functions never touch global mutable state or call exported SV tasks).

## 2. Memory Safety, Determinism & Build Integration
- [ ] No buffer overruns on open arrays (`svLeft`/`svRight`/`svSize` checked); allocated handles are freed deterministically on teardown.
- [ ] Zero dependency on wall-clock time, host pointer addresses, or unseeded host RNG inside model logic (fully reproducible from simulation seed).
- [ ] Bazel `BUILD` exposes the shared library cleanly to `sv_lib` without hardcoded machine-local paths or host `/tmp` assumptions.
