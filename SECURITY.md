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

## Verifying a release

Releases are built by GitHub Actions from a tag on the reviewed `main` branch
and uploaded to PyPI with trusted publishing, so no PyPI password or API token
exists for this project. Each file on PyPI carries a signed attestation that
links it to the exact workflow run that built it. You can see it on the PyPI
file page under "Provenance", and the SHA-256 of every file is listed in the
release workflow's run summary.

The GitHub action installs only the exact wheel hash you give it, so pin both
the action commit and the `wheel-sha256` input.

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
