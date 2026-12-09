# Controlled Python research runtime

Docker Desktop 4.101.0 / Linux Engine 29.10.1 and official Python SDK 7.2.0
are deployed under explicit user authorization. Program and main WSL disks
are on D:. No reboot was issued. See image.json for the immutable image and
actual scientific package versions. Build only this directory, never the repo.

The single Agent uses Deep Agents native file/execute tools in a synthetic-only
container. Author `/workspace/method/method.py` defining `run(inputs, output_dir)`;
helpers may live beside it. Formal input aliases map to Parquet directories.
Invent samples and optional Python assertions, then use trial_method. Successful
identical trials are reused; a code change requires a current successful trial.
The platform captures current code/runtime for submit_plan, without schema forms.

Authoring and trial containers never mount `/inputs`, `D:/数据/QDCData`, credentials,
Docker socket, network, or host privileges. The immutable root is read-only, uid is 1000.
Only session-scoped `/context` (read-only), `/results` (read-only), and the shared
non-sensitive experience `/library` (read-write) are mounted into the development
container. Docker local managed tmpfs volumes have 768MiB workspace and 128MiB tmp
quotas. Process memory is separately 2GiB; SDK archive writes may charge daemon memory,
so conservatively budget about 2.875GiB plus overhead per instance. CPU/pids/time/output
budgets remain physical controls, not research row/column/operator menus.

Only explicit user-approved start (`approved=True, start=True`) may create a formal
input copy. The private execution container mounts only that derived copy read-only at
`/inputs`, never `D:/数据/QDCData` itself, and is kept outside the Agent toolset rather
than gated by a container attribute. Real outputs and logs stay local. Do not expose
private execution as Agent tools. Unknown/failed execution does not automatically retry.
Successful starts reuse current results. No host execution fallback or restart/recovery
system exists.

Real-container tests require SERENDIPITY_SANDBOX_TEST_IMAGE set to image.json's
image_id. An unset image is a skip, not a pass. Run test_method_sandbox_integration,
test_single_agent_project, test_single_agent_python_execution and
 test_single_agent_python_entry. Fixed provider + real Docker verifies plumbing,
not autonomous research. Detailed acceptance is in controlled-method-progress.md.
