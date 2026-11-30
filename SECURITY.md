# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Reporting a vulnerability

Please report vulnerabilities privately. Open the Security tab of this
repository and use "Report a vulnerability" to create a private Security
Advisory. Please do not open a public issue for a security problem.

I will respond within 7 days.

## Scope

In scope:

- Code execution, file writes or network access caused by scanning a crafted
  Luau file or configuration file.
- Crashes or hangs on malformed input that could be used to block a CI job.
- Path handling problems, such as reading or reporting files outside the
  scan root.
- Vulnerable or compromised dependencies and build or release workflow issues.

Out of scope:

- Missed detections or false positives in the scan rules. Please file a normal
  issue for those.
- Vulnerabilities in the Luau code being scanned.
