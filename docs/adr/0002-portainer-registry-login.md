# 2. Portainer pulls every app image with a GHCR registry login

**Status:** Proposed · 2026-12-18

## Context

Each app's release workflow pushes its images to `ghcr.io/liamcco/<image>`. GHCR makes a new
package private when it's first pushed, even if its repository is public, and the package's
visibility doesn't follow the repository's later.

The images ended up mixed: csk-hub, Klokkylen and Utantill were made public by hand, while Bookie
and Chalmers Sångkör stayed private. Utantill's first deployment failed with `unauthorized`
while its package was still private: the public images had hidden that Portainer couldn't pull
a private one.

The options we weighed:

- **Public images, no credentials.** Nothing to rotate. But every new package needs a manual
  step that goes against GitHub's default, it's easy to forget, and making a package public
  can't be undone.
- **A registry login in Portainer.** Works with GitHub's default, so a new image needs no extra
  step. The cost is a token someone owns and renews.

## Decision

- **Portainer pulls with one GHCR registry**, `ghcr-liamcco`, set up as in
  [portainer-setup.md](../../runbooks/portainer-setup.md#2-add-the-ghcr-registry). Every stack
  uses it, whether its images are public or private.
- **New packages stay private.** Nobody needs to change a package's visibility. Images already
  made public stay public, since GHCR can't make them private again.
- **The token is a classic personal token with only `read:packages`**, because GHCR doesn't
  accept fine-grained tokens. Its owner and expiry date are recorded where the maintainers keep
  shared credentials, and it's renewed before it expires.

## Consequences

- When the token expires or its owner loses access, every stack with a private image fails to
  pull with `unauthorized` or `denied`. Running stacks keep running; only new deployments fail.
  The fix is a new token in the registry ([deployment.md](../../runbooks/deployment.md#the-registry-token)).
- The token reads every package its owner can read, not only these.
- Public images don't prove the login works. Check it with a private image.

## When the images move to `chalmers-choir`

Then the token should belong to a machine account that's a member of the organisation, instead of
a maintainer. It reaches only what the organisation grants it and doesn't leave with a person.
Rename the registry to match, and keep a single ghcr.io registry in Portainer.
