# Public acquisition subprocess boundary (isolated candidate)

`candidate_commands.CandidateCommands` already enforces verified owner access,
one concurrent stage and strict worker JSON. A future trusted worker binding
must receive only the canonical public URL, never an actor/session/cookie.
`PublicWorker` specifies the absolute trusted Node binary, repository-fixed
`acquire-public.cjs` and URL argv, but **rejects every live call**. There is no
configuration switch to enable it, and no production route or provider access
is introduced.

The synthetic-only process primitive uses a private temporary HOME/TMPDIR/XDG
location and explicit minimal environment (no inherited credentials, proxy,
Node loader options or API keys), no shell or stdin, discarded stderr and at
most 6,000,000 bytes of stdout when used with `MAX_JSON_BYTES`. The intended
limit is 25 seconds plus at most 2 seconds for reap. Nonzero exits, incomplete
output, timeout or oversize become a generic error. The Linux process group
is killed before reaping its leader on success or failure; the leader's
unreaped PID prevents group ID reuse.

**Remaining mandatory boundary:** a process group cannot contain descendants
that start their own session (Playwright/Chromium can do so). Before exposing
this binding, implement an actual dedicated Linux cgroup or isolated worker
container and independently demonstrate that all descendants, including a
detached subprocess, are gone after success, error and timeout. Enforce
resource limits (memory, PIDs, CPU and writable disk), no secret-bearing
filesystem mounts, and the existing public-only network policy at OS level.
The temporary directory and stdout limit alone do not enforce those limits.
Do not treat a config boolean, ordinary process-group tests or the synthetic
UI as evidence of containment. Provider access remains out of scope for these
tests.

Run the synthetic tests from the repository root with the local calculation
modules available in the same way as other Dracoviz Python tests:
`python -m unittest discover -s tools/dracoviz-import -p test_public_worker.py -v`.
Tests never launch Chromium or access the network.
