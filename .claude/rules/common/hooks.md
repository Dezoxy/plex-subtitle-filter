# Hooks

Pre-tool hooks guard sensitive and destructive operations. Post-tool
hooks provide feedback on changed files. Treat hook output as evidence
and read the reported reason before retrying an operation. Resolve
routine findings in scope and obtain owner approval when the operation
requires it. Preserve Git and agent hook protections.

Run the repository gates directly for closeout, including when a session
has no active hooks. Hook startup or a successful edit is insufficient
evidence that a check ran.
