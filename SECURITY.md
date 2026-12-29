# Security

Bloodpipe reads event logs that can be confidential, so it treats every input
as untrusted data. The rules it follows are in brief section 13.

## Report a vulnerability

To report a vulnerability, use GitHub's private vulnerability reporting on this
repository: open the **Security** tab and choose **Report a vulnerability**. Do
not open a public issue, and do not attach a real event log; describe the input
or send a synthetic one that reproduces the problem.

## Scope

In scope:

- Anything that makes Bloodpipe read outside the paths it was given, follow a
  substituted symlink, or write outside its private temporary directory.
- Output that leaks log content the brief excludes: SQL text, host or user
  names, paths, environment values, or stack traces.
- Terminal escape sequences from a log reaching your terminal.
- Crashes, hangs, or unbounded memory or disk use on crafted input.

Blood is pre-alpha, and its cryptography and TLS are unaudited. Bloodpipe uses
neither.
