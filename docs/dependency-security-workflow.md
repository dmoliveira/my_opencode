# Dependency checks in OpenCode V2

The [native profile](../opencode.json) loads no gateway. The old
`dependency-security` requests were intercepted by the OpenCode 1.x plugin.
They are not shell executables or V2 shortcuts. The [tagged Python/uv workflow](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/dependency-security-workflow.md)
preserves the original instructions and evidence.

## Working on this repository

Use the [local checks](tooling-quick-ref.md#local-checks) for the affected package
and review dependency changes with their lockfiles in the [pull request](../CONTRIBUTING.md).

## Experimental adapters

The [native shell probe](specs/opencode-v2-dependency-boundary-contract.md)
and [isolated profile probe](specs/opencode-v2-dependency-profile.md) measure
specific behavior on OpenCode 2.2.5. A passing measurement does not authorize
installation. The [owner admission proposal](specs/opencode-v2-owner-admission-proposal.md)
describes outstanding requirements.
