# Troubleshooting

Start with what you see. If a new version broke something in production,
[roll back](releases.md#roll-back) first and look for the cause afterwards.

## Where to look

- **What should run:** `production/<app>/compose.yml` or `staging/<app>/compose.yml` on `main`.
- **What runs:** `https://<address>/api/health`, which answers with the version.
  [All addresses](architecture.md#environments).
- **Whether it was deployed:** the comment from *Check deployment* on the pull request, or the run of
  *Propose deployment* if the bot merged it.
- **The containers:** Portainer → **Stacks** → the stack. `migrate`, `provision` and `setup` should have
  exited with code 0, and everything else should be running.
- **The logs:** [Grafana](observability.md#search), or **Logs** on the container in Portainer.

## A released version doesn't arrive

| What you see | What to do |
| --- | --- |
| The app's *Release* run failed | Follow [Release recovery](https://github.com/chalmers-choir/.github/blob/main/docs/release-recovery.md) |
| The staging pull request is open and says *Manual merge required* | Expected. [Review and merge it](releases.md#merge-a-deployment-that-waits) |
| Staging is updated but there is no production pull request | Rerun the failed run of *Check deployment*, or of *Propose deployment* if the bot merged staging itself. Test releases never get one |
| *Propose deployment*: `Infrastructure changed during deployment` | Something else was merged meanwhile. Rerun it |
| `Timed out waiting for stacks`, or `stacks … returned failure` | Open the pull request's checks and fix what failed. Then rerun it |
| `Deployment freeze active` | Someone [froze deployments](deployment-policy.md#freeze-deployments). Ask why before you remove the freeze |
| `Live pins differ from requested release` | Staging runs another version, usually a newer one. See [A fix while staging is ahead](deployment-policy.md#a-fix-while-staging-is-ahead) |
| `Refusing the hotfix` | Production runs another version line than the fix. Release the fix for the line in production |
| `Refusing production downgrade` | Production already runs a newer version. To go back, [roll back](releases.md#roll-back) |
| Something else, or no run at all | [Start the deployment by hand](releases.md#start-a-deployment-by-hand) |

## Merged, but the old version still runs

Portainer looks every five minutes. After that, open the stack in Portainer. If it shows an error, or the
new containers didn't start:

| Message | Cause | What to do |
| --- | --- | --- |
| `Set <NAME>` | A required setting is missing. The old version keeps running | [Add it](environment.md#adding-changing-or-removing-a-variable) and send it to Portainer |
| `denied` or `unauthorized` when pulling | A new image isn't public | Run `scripts/setup/wizard-ghcr.sh`. It checks every image and shows how to publish one, which can't be undone |
| `:unpinned` can't be pulled | The stack is missing its second Compose file | Add `production/<app>/compose.yml` or `staging/<app>/compose.yml` as an additional path |
| `all predefined address pools have been fully subnetted` | Docker on the server has room for about 30 networks, shared with GUD, and they are all taken. The old version keeps running | [Make room](#make-room-for-a-network) |
| `network … not found` | A shared network is missing | Create it as in [the setup guide](setup.md#5-the-shared-postgresql) |

If nothing is wrong there, check that **GitOps updates** are on, or choose **Pull and redeploy**.

### Make room for a network

Use the networks a stack already has instead of adding one:

- A service that is on `traefik_proxy` can reach the internet and doesn't need `default`. Compose creates no
  `default` network when every service lists its networks without it.
- Compose never removes a network that a stack has stopped using. Remove it in Portainer under **Networks**,
  but only if its name starts with one of [our stacks](architecture.md#environments). The others are GUD's.

GUD can also give Docker more room, with `default-address-pools` in the server's Docker settings. That
restarts Docker, and every container with it.

## The app doesn't start

| What you see | What to do |
| --- | --- |
| `migrate` failed with `csk-postgres did not answer` | The database server is down or not on the app's network. Check the `postgres` stack, then redeploy the app |
| `migrate` failed with a database error | The new version hasn't started. If the error says that the server is starting up, redeploy. Otherwise the migration is wrong, or meets data it didn't expect. Release a fix, and don't edit the database by hand to get past it |
| The app restarts again and again | Its log usually names a wrong setting. [Change it](environment.md#change-a-value) |
| The app restarts now and then, and nothing in its log says why | It may have reached its [memory limit](architecture.md#memory-limits). Watch how much it uses under **Stats** in Portainer. Look for a leak before you raise the limit |
| `password authentication failed` | The app and `postgres` have different passwords. [Send both](environment.md#rotate-a-generated-secret), `postgres` first |

## The app runs, but something doesn't work

| What you see | What to do |
| --- | --- |
| `/api/health` answers 503 | The app can't reach its database. Check the `postgres` stack and the app's log |
| All apps are down | Check the `postgres` stack, then Traefik and the server with GUD |
| The browser shows Traefik's 404 page or a certificate warning | The address doesn't point to `portainer.chs.se` in DNS, or the container isn't running |
| *Check deployment* says `web marker …` | The API is updated but the web container isn't. Check that both have the same version in the Compose file, and look at the web container's log |
| Sign-in through Hub fails | Check that Hub is up, and that the client's callback in Hub [matches](credentials.md#hub-sign-in-clients) |
| Uploads or images fail | See [file storage](storage.md#if-uploads-fail) |
| Emails don't arrive | Check `EMAIL_MODE` and `SMTP_*` for [the app](credentials.md#from-outside) |
| Dev shows an old version | See [Dev](dev.md#recovery) |
| Log lines are missing in Grafana | See [Logs](observability.md#when-something-is-down) |

## GitHub is the problem

If Actions or GitHub is down, use the [emergency guide](emergency.md).
