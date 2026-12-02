# VAD absolute-time mapping implementation plan

1. [x] Add failing tests for UTC/local VAD interval boundaries and unknown-time legacy behavior.
2. [x] Implement a pure temporal-contract helper that enriches intervals without mutating input or fabricating timezone data.
3. [x] Integrate enrichment immediately after VAD analysis, before category lists and ASR windows are generated.
4. [x] Verify normal and no-speech JSON outputs, full processing tests, compile, and diff checks.
5. [x] Update processing README and project report with the actual contract and verification evidence.

Result: implementation and test evidence recorded in docs/reports/2026-12-02-vad-absolute-time.md.
