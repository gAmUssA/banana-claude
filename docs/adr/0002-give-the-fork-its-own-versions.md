# 0002: Give the fork its own versions

- Status: accepted
- Date: 2026-12-25

## Context

ACR finds updates through GitHub releases, and a release needs a version that
matches its tag. ADR 0001 left the version to upstream and asked for a new
decision before the fork is published separately. Upstream tags look like
`v3.1.0`, and the fork carries copies of them.

Options considered: reuse upstream versions, add a suffix to them, or count
separately. Reuse blocks fork-only releases and can collide with a later
upstream version. Suffixes become prereleases, which ACR does not offer as the
latest version, or build metadata, which does not order releases.

## Decision

- The ACR package has its own semantic version, starting at 0.1.0.
- Fork tags are the bare version, such as `0.1.0`. Tags with a `v` stay
  upstream's.
- `docs/fork-changelog.md` records each fork release and its upstream version.
- Upstream's plugin version, README and changelog stay untouched. The rest of
  ADR 0001 still applies.
- Releases are published by hand from a green merge commit.

## Consequences

- `acr install gamussa/banana-claude` and `acr update` work.
- The package version differs from the version inside the skill. The changelog
  connects them, and a test checks the newest entry.
- An upstream sync reaches ACR users only after a fork release.
