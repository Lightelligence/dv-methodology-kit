# Performance Fake-Pass Anti-Pattern Catalog (`dv-perf-review`)

Use this catalog during independent read-only review to hunt for **false passes**
in UVM monitors, checkers, stimulus, and regression evidence.

| # | Anti-Pattern | How It Lies | Concrete Verification Check |
| :--- | :--- | :--- | :--- |
| 1 | **0-Cycle Credit / Ideal Memory Stub** | VIP returns credits in 0 cycles or memory responds with fixed latency and no refresh/bank conflict, hiding BDP starvation and stalls. | Inspect TB/VIP config & `measurement.md` Model Fidelity section; verify realistic turnaround delay and memory timing model. |
| 2 | **Under-Driven Stimulus (Low Offered Load)** | Generator fails to saturate target rate (e.g., 40% offered load), so queues stay empty and latency looks artificially low. | Verify offered load is measured at the generator independently of DUT acceptance and gated in `validity`. |
| 3 | **Momentary Peak as Sustained Concurrency** | Max outstanding briefly touches 32 for 1 cycle, while average/P10 occupancy is 6 due to bubbles. | Inspect concurrency distribution/time-series, not just `max_outstanding`; require sustained metric over observation window. |
| 4 | **Non-Converged Warm-up (Climbing Queue)** | Measurement starts before queues/caches/credit pools stabilize, or queues are still growing monotonically at window end. | Run `verify_samples.py` split-window steady-state drift check (`half1` vs `half2` mean drift) and inspect queue depth trend. |
| 5 | **Silent Censored / Dropped / In-Flight Samples** | Timed-out, dropped, retried, or uncompleted drain transactions are skipped from latency arrays, making P99 artificially clean. | Check monitor accounting: `tx_started == tx_completed + tx_dropped + tx_timeout + tx_in_flight`; run `verify_samples.py` censored check. |
| 6 | **Coarse SV Histogram Truncating Tail** | SystemVerilog monitor bins latency in wide buckets or caps max bin at 200 ns, misreporting P99/P99.9. | Recompute percentiles independently from raw JSONL/CSV samples via `verify_samples.py --evidence <run.json>` and compare. |
| 7 | **Multi-Flow Averaging Hiding Starvation** | Aggregate P99 passes across 8 initiators while 1 initiator is starved or suffers HoL blocking. | Inspect per-flow `flow_id` breakdown and Jain's Fairness Index in `verify_samples.py`; check worst-flow P99/max. |
| 8 | **Stimulus-Only Coverage** | Covergroups sample sequence config knobs instead of actual DUT buffer fullness, arbitration contention, and backpressure. | Trace covergroup sampling triggers to DUT/interface signals, not sequence item fields. |
| 9 | **Clock / Unit / Boundary Drift** | Mixing `ns`/`ps`, measuring last-beat-to-first-beat instead of first-bit-to-first-bit, or running downstream clock faster than spec. | Cross-check raw waveform timestamps via `xverif` / `wave-inspector` against monitor-logged start/end timestamps. |
| 10 | **Low-Power Disabled in Perf Runs** | Perf tests tie off CG/PG/L1 to always-on, hiding wakeup latency spikes that occur in production config. | Compare perf slot config flags against release RTL/power config; flag any disabled low-power feature. |
| 11 | **Cherry-Picked Reruns** | Engineers rerun a flaky contention test until one attempt passes and drop earlier failed attempts from `evidence/`. | Verify `evidence/index.json` provenance from trusted collector; `gate.py` blocks duplicate current records as `INVALID`. |
| 12 | **Same-Source Circular Verification** | Monitor and checker share the same buggy timestamp queue or RTL debug counter. | Require independent cross-check (waveform via `xverif`, independent protocol counter, or reference model) in `qualification.json`. |
