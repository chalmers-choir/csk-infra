# Releases and deployments

[Release a version](https://github.com/chalmers-choir/.github/blob/main/docs/releasing.md)
in the application. The release workflow dispatches Propose deployment directly
after publication. Infra validates the request and pins the same digests through
a staging PR, waits for Portainer, verifies both API and web, and stops there
for prereleases. Stable versions including 0.x get a production PR after verification.
[Deployment policy](deployment-policy.md) governs automatic merge, live verification,
freezes, concurrent releases, migrations and staging-ahead exceptions.

For migrations and configuration changes, [merge staging manually and wait for
the production PR](deployment-policy.md#deploying-changes-that-need-review).
Use the original infra run for retries. An identical deployment repeats verification.
Manual dispatch without SHA is the legacy operator path and requires manual
production review. Check staging explicitly before merging that PR.
See [staging](staging.md) for stack setup.

## Environment variables

Variables are where an app and this repository most easily drift: an app starts reading a new
variable, and production doesn't have it. The app repository says what the app reads, and the
deployment PR here brings production in line before it's merged. The steps, and what checks them,
are in [environment.md](environment.md#adding-changing-or-removing-a-variable).

## Proposing by hand

If the automatic PR didn't appear (no `CSK_INFRA_TOKEN`, or an expired one: the app's *Release* run says which), run **Actions → Propose deployment → Run workflow** here with the
app, version, image references from the release notes, release link and whether it has
migrations. Or edit the pins yourself in a PR:

```yaml
x-api-image: &api-image ghcr.io/chalmers-choir/csk-hub-api:0.5.0@sha256:…
x-web-image: &web-image ghcr.io/chalmers-choir/csk-hub-web:0.5.0@sha256:…
```

Use the same release for every image of a stack.

An app without a folder under `production/` gets no PR: add its stack first
([setup.md](setup.md#9-adding-a-new-app-later)).

## Roll back

Revert the deployment PR and merge the revert; Portainer redeploys the previous images.

A revert doesn't undo database migrations. If the new release changed the schema in a way the old
version can't read, don't revert: fix forward, or restore a backup only after deciding what data
written since then you can lose. Pause the stack's GitOps updates in Portainer while you decide.

## Emergency changes in Portainer

If you change a stack in Portainer's editor, copy the change into a PR here straight away.
Otherwise the next poll overwrites it.
