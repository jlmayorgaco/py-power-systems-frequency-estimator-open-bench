# Release tag signing rehearsal

The `Sign a release tag object` workflow is available through manual dispatch
on `main`. The repository variable `OFB_ENABLE_SIGNING` must equal `true` and
the `release-signing` environment must allow the job. Configure environment
reviewers and branch protection before enabling it.

Supply a stable tag such as `v0.2.0` and the full SHA of the dispatched
commit. The workflow checks the local HEAD, package version and absence of an
existing tag. It downloads gitsign 0.18.0 for Linux amd64 and checks its pinned
SHA-256 before use. Git signs an annotated tag with the GitHub Actions OIDC
identity. Verification checks the workflow identity on `main` and the GitHub
Actions OIDC issuer.

The `signed-tag-object` artifact contains only `tag.object`, the raw Git tag
object. It expires after one day. The tag reference exists only in the runner
checkout. The workflow has read access to repository contents and permission
to request an OIDC token. It does not push refs or create a release.

Running the workflow requires separate authorization for keyless signing.
Sigstore services may receive the signing request and record signature
material in a transparency log. Review the identity, target commit, tag and
environment approval before dispatch. The workflow does not use private keys.
The local tests inspect the workflow configuration and do not request tokens
or perform signing.

## Verify and optionally install a local tag

After downloading `signed-tag-object`, extract its `tag.object` to a local
file. With Git and gitsign installed, verify it from the intended checkout.
Use the full lowercase SHA of its current HEAD.

```sh
python scripts/verify_signed_tag.py tag.object --tag v0.2.0 --sha <commit>
```

The verifier checks the object headers, HEAD and both committed and local
package versions. It checks the signature in an isolated Git working directory without checking out files.
The temporary repository reads the original Git objects through an alternates
file with LF endings on every platform. The verifier requires
the pinned workflow identity and GitHub Actions issuer. Sigstore trust data
may require network access during verification. Review the target and verified
identity before requesting installation.

```sh
python scripts/verify_signed_tag.py tag.object --tag v0.2.0 --sha <commit> --install
```

Installation repeats verification and creates the local tag only if the ref
does not already exist. Git worktrees share local tag refs. The command never
overwrites an existing tag or pushes anything to a remote.
