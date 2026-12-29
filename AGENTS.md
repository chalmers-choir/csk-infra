# Agent instructions

## Shared instructions

Before you start, read the instructions that all CSK repositories share. They aren't in this repository, so
fetch them:

```sh
curl -fsSL https://raw.githubusercontent.com/chalmers-choir/.github/main/AGENTS.md
```

If the network is blocked, ask for permission to run it. If you still can't read them, say so and continue
with this file.

## This repository

- **Merging to `main` deploys**, to production too. Never merge without a maintainer's yes, and merge one
  pull request at a time.
- Start from the [documentation](docs/README.md). [Architecture](docs/architecture.md) explains the parts,
  and [scripts](scripts/README.md) lists the checks and what each script changes.
- Never commit `.secrets/` or print a decrypted value. Settings are changed as described in
  [change a setting or secret](docs/environment.md).
- Don't run a script that changes Portainer, GitHub or a server unless the maintainer asked for it.
  `scripts/csk portainer plan` only compares.
- Give a maintainer commands one step at a time, with what to expect. Keep the command that plans apart
  from the one that applies.
- Other repositories link to the pages in `docs/`, so don't move or rename them.
