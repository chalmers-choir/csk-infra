# 2. App images are public on GHCR; Portainer pulls them without credentials

**Status:** Proposed · 2026-12-18

## Context

Each app's release workflow pushes its images to `ghcr.io/liamcco/<image>`. GHCR makes a new
package private when it's first pushed, even if its repository is public, and the package's
visibility doesn't follow the repository's later. Pulling a private image needs a registry
login in Portainer.

The setup runbook assumed private images and a `ghcr-liamcco` registry in Portainer, but the
images ended up mixed: csk-hub and Klokkylen were made public by hand, while Utantill, Bookie and
Chalmers Sångkör stayed private. Utantill's first deployment failed with `unauthorized`.

The options we weighed:

- **Private images, a registry token in Portainer.** GHCR takes only a classic personal token with
  `read:packages`, owned by one maintainer. It can read every package that person can read, not
  just these, and it expires. When it does, every stack fails to pull with the same vague
  `unauthorized`, possibly long after anyone remembers the token exists.
- **Public images, no credentials.** Nothing to rotate or expire. Each new package needs one
  manual step: making it public after its first release.

Every app repository and this repository are public, so anyone can build the same images from
the source already. Keeping the images private hides nothing.

## Decision

- **Every app image is public.** After an app's first release pushes a new package, a
  maintainer makes it public (Package settings → Danger Zone → Change visibility). GitHub offers
  no default for this on a personal account.
- **Portainer has no GHCR registry.** It pulls the images anonymously.
- **The deployment PR checks it.** [propose-deployment.yml](../../.github/workflows/propose-deployment.yml)
  tries to pull each image anonymously and flags a private one in the PR, so it's caught before
  merging rather than on Portainer's next poll.
- **Images must hold no secrets.** Anything built in (such as `VAPID_PUBLIC_KEY` in csk-hub's web
  image) must be safe to publish. Secrets stay in the stack's environment variables.

## Consequences

- One manual step per new package, easy to forget. The deployment PR's check is the safety net.
- Making a package public can't be undone on GHCR. An image that later must be private needs a
  new package name.
- The `ghcr-liamcco` registry and its token can be removed from Portainer, and the token revoked.

## Revisit when the images move to `chalmers-choir`

With every image under the organisation, a registry login becomes reasonable again: a machine
account that belongs to the organisation can hold the `read:packages` token, so it reaches only
what the organisation grants it and doesn't leave with a maintainer. Private images would then
cost one credential owned by the choir rather than by a person. Decide then whether that's worth
it; it's needed only if an image must not be public.
