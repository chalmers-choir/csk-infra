# CSK infrastructure documentation

How to run, change and repair the servers behind Chalmers Sångkör's apps.

**New here?** [Getting started](getting-started.md) gives you access and sets up your computer.
[Architecture](architecture.md) explains the parts and how they fit together.

## I want to

- [Deploy a release](releases.md), or [roll one back](releases.md#roll-back)
- [Change a setting or a secret](environment.md), or
  [check that Portainer has the same ones as Git](environment.md#check-that-git-and-portainer-match)
- [Propose a change](getting-started.md#only-proposing-a-change) without access to the server
- [Try a pull request on dev](https://github.com/chalmers-choir/.github/blob/main/docs/shared-dev.md)
- See whether the apps work in [CSK Ops](https://ops.chalmerssangkor.se), their
  [traffic and errors](observability.md#dashboards) in Grafana, or [search the logs](observability.md#search)
- [Inspect host CPU, memory and Docker volume capacity](host-metrics.md)
- [Choose who gets an email when something breaks](observability.md#add-or-remove-someone)
- [Read test emails in Mailpit](mailpit.md)
- [Look into a database](database-browser.md)
- [Check or repair an app from its console](maintenance.md)
- [Give someone access, or remove it](secrets-cli.md#add-or-remove-a-maintainer)

## Something is wrong

- [A deployment failed, or an app is down](troubleshooting.md)
- [Roll back](releases.md#roll-back)
- [GitHub Actions or GitHub is down](emergency.md)

## Less often

- [Add a new app](add-an-application.md)
- [Work with the database](postgres.md) or [file storage](storage.md)
- [Set up production from nothing](setup.md), [staging](staging.md), [dev](dev.md),
  [log collection](observability.md#set-it-up) or [test emails](mailpit.md#set-it-up)

## Look something up

- [Credentials](credentials.md): every password, key and token, and how to renew it
- [Encrypted secrets](secrets-cli.md): the `scripts/csk secrets` commands and their messages
- [Deployment policy](deployment-policy.md): what deploys by itself, and what waits for a person
- [Scripts](../scripts/README.md): what each script does
- [Addresses and stack names](architecture.md#environments)

## Changing these pages

Follow the [documentation conventions](https://github.com/chalmers-choir/.github/blob/main/docs/documentation.md).
Some facts have their home in a file that a check or a deployment reads, so link to it instead of
copying it:

| Fact | Home |
| --- | --- |
| Which variables a stack has, and where each value comes from | its `stack.env.example` |
| A stack's services and start order | its `compose.yml` |
| Which version runs | `production/`, `staging/` and the `dev` branch |
| A script's options | its `--help`, or the comment at the top |
