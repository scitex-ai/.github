# Security Policy

This policy applies to every repository in the `scitex-ai` organization that
does not carry its own `SECURITY.md`, and to the hosted service at
https://scitex.ai.

## Reporting a vulnerability

Please do not open a public issue, pull request or discussion for a
suspected vulnerability.

Report it privately by one of these routes:

1. GitHub private vulnerability reporting: the **Security** tab of the
   affected repository, then **Report a vulnerability** (where enabled).
2. Email: security@scitex.ai

Include what you can of the following:

- the affected repository, package version or URL
- steps to reproduce, or a proof of concept
- the impact you expect
- whether the issue is already public anywhere

## What to expect

- Acknowledgement within 3 business days.
- An initial assessment, with a severity and a planned fix window, within
  10 business days.
- Coordinated disclosure: we fix first, then publish an advisory where one is
  warranted. We credit reporters who wish to be credited.

## Supported versions

Security fixes go into the latest released version of each package and into
the hosted service. Older releases are not patched; please upgrade.

## Scope and good faith

Test only against your own accounts and data. Do not access, modify or delete
other users' data, degrade the service, or use automated scanning that
generates heavy traffic against https://scitex.ai. We will not pursue
action against good-faith research that follows this policy.

Machine-readable contact: https://scitex.ai/.well-known/security.txt
