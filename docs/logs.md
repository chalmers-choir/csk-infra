# Logs

The `logs` stack collects the output of the CSK containers and makes it searchable at
`https://logs.chalmerssangkor.se/select/vmui/`. There is one, shared by production, staging and dev.

```text
container ─▶ Docker's fluentd driver ─▶ vector (127.0.0.1:24224) ─▶ victorialogs ─▶ search page
                     └▶ Docker's local copy, which Portainer's Logs view reads
```

**Only containers that use the fluentd driver are collected.** The stacks still write to Docker
alone. Their `x-logging` blocks change in a separate PR once this stack runs
([below](#send-a-stacks-logs-here)).

## Set it up

1. Run `scripts/generate-secrets.sh`, which generates `LOGS_PASSWORD`. Encrypt
   `production`, review, commit and merge ([secrets-cli.md](secrets-cli.md)).
2. On the host, check that port 24224 on 127.0.0.1 is free and that the disk has 11 GB to spare:
   10 GB of logs and up to 0.5 GB waiting to be stored. Lower `LOGS_MAX_DISK` if it doesn't.
3. **DNS:** a CNAME `logs.chalmerssangkor.se → portainer.chs.se`.
4. Create the stack with `scripts/wizard-portainer-stack.sh`: production, then `logs`.
5. **Check:** both containers are running, and the search page asks for a sign-in. The user is
   `csk` and the password is `LOGS_PASSWORD`. The page is empty until a stack sends its logs.

## Search

Choose a time range and write a [LogsQL](https://docs.victoriametrics.com/victorialogs/logsql/) query:

| To find | Query |
| --- | --- |
| Everything from one stack | `{stack="csk-bookie"}` |
| Errors in production | `environment:production level:in(error, fatal)` |
| Everything one request did | `requestId:"<X-Request-ID from the response>"` |
| Slow requests | `_msg:="request.completed" durationMs:>1000` |
| The audit trail | `audit:true` |

The apps' fields are described in the
[application contract](https://github.com/chalmers-choir/.github/blob/main/docs/application-contract.md#logging).
Every line also has `stack` and `container`, which come from Docker. Output that isn't a JSON
object, such as PostgreSQL's, is kept as text without a level. Docker splits lines over 16 KB, so
a longer JSON line arrives as several pieces of text.

## How long logs are kept

30 days, or less if they pass `LOGS_MAX_DISK`: the oldest day goes first. The number of days is
`-retentionPeriod` in the Compose file. Logs are not backed up.

## Send a stack's logs here

Replace the stack's `x-logging` block with this one:

```yaml
x-logging: &logging
  driver: fluentd
  options:
    # Start and keep running when the logs stack is down.
    fluentd-async: "true"
    fluentd-buffer-limit: "8192"
    fluentd-sub-second-precision: "true"
    mode: non-blocking
    max-buffer-size: 4m
    labels: com.docker.compose.project,com.docker.compose.service
    # Docker's own copy, for Portainer's Logs view: at most 5 × 10 MB per container.
    cache-max-size: 10m
    cache-max-file: "5"
```

Changing it recreates the stack's containers, so the app is briefly down.

## When something is down

- **The `logs` stack:** apps start and run as usual, and Portainer still shows their logs. Docker
  holds up to 8192 lines per container and sends them when `vector` is back. Lines beyond that, or
  from a container that stops meanwhile, are missing from the search page.
- **`victorialogs` alone:** `vector` keeps up to 512 MB on disk and sends it later.
- **The search page is missing lines:** read `vector`'s and `victorialogs`' own logs in Portainer.
  They stay in Docker.

## Who can read and write

The search page has one shared password. Traefik only publishes the search paths. Port 24224 has
no password, but listens only on the host itself, so anyone who can run programs on the host can
add lines. To change the password, empty `LOGS_PASSWORD` in `.secrets/logs.env`, run the
generator, and encrypt and apply it as usual.
