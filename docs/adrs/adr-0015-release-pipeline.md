# Architectural decision record (ADR) 0015: Publish the sdist and make releases idempotent

## Status

Accepted. A tag publishes native wheels and exactly one source distribution to
PyPI, attests every artefact, mirrors the same bytes to the tag's GitHub
Release, and completes a re-run of the same tag without uploading anything new.

## Date

2026-11-04.

## Context and problem statement

Stilyagi had no release pipeline. `smoke.yml` built wheels on three platforms
and installed them, but it published nothing: it proved the PyO3 boundary
rather than shipping it. The repository is now at its first release, so the
question is no longer whether to publish but what a published tag must mean.

Four constraints shaped the answer, and each rules out the obvious shortcut:

- **A source distribution must be publishable.** PyPI accepts a project page
  that carries an sdist and wheels, and downstream packagers — Linux
  distributions in particular — build from the sdist rather than the wheel
  built for a different platform. A release that is wheels only silently
  excludes them.
- **A tag can be pushed twice.** Fixing a broken workflow and re-running, or
  re-pushing a corrected tag, must converge on the published release rather
  than fail on "file already exists". PyPI rejects a second upload of an
  existing filename outright, so a naive re-run does not merely waste work; it
  fails.
- **Rebuilt artefacts are rarely byte-identical.** Re-running `maturin build`
  produces different bytes: build metadata, timestamps and ordering all move. A
  re-run that uploads a rebuilt wheel under an existing name is rejected by
  PyPI, and one that re-attaches a rebuilt wheel to the release leaves the two
  destinations holding different bytes under the same name.
- **The bytes must be attributable.** A published artefact should carry proof
  of which commit and which run produced it, and that proof should not be
  overwritten by the next run.

The reference implementation is
[`leynos/cuprum#488`](https://github.com/leynos/cuprum/pull/488), adopted here
with the names and destinations changed to Stilyagi's. Cuprum's repository
carries composite actions under `.github/actions/`; this repository has none,
so the steps those actions performed are inlined into the jobs.

## Decision drivers

- One tag, one outcome: every artefact the release promises reaches both
  destinations, or the GitHub Release stays a draft.
- Re-running the tag is safe, and is the normal repair for a failed release.
- No artefact is ever overwritten, in either destination.
- Nothing reaches PyPI or GitHub that was not built and attested by a workflow
  run, so no developer machine can publish.
- The release jobs hold a token only for the destination they write to.

## Decision

### The reusable build workflow

`.github/workflows/build-wheels.yml` is a `workflow_call` workflow with
`permissions: {}` at the top level and per-job scopes beneath. It has three
jobs:

- `build-linux` builds `x86_64` and `aarch64` wheels in a matrix. The
  `aarch64` wheel is cross-compiled in the pinned `manylinux_2_28-cross`
  container, whose aarch64 toolchain runs natively on the x86_64 runner, so no
  emulation is involved in the build. Only the `x86_64` leg also builds the one
  sdist, with `uv build --sdist`, so exactly one source distribution exists per
  run. Both legs build through maturin 1.14.1 against `manylinux_2_28`.
- `build-hosted` builds the macOS `arm64` and `x86_64` wheels and the Windows
  wheel, since each of those targets needs its own runner.
- `verify-wheel-install` proves the published wheels run and that the sdist
  rebuilds. It is the step that makes "the sdist is publishable" a tested claim
  rather than an assumption. It imports the `x86_64` wheel directly, registers
  QEMU, and imports the cross-built `aarch64` wheel in an arm64
  `python:3.14-slim` container. The build stays native; emulation is confined
  to that runtime proof, so a wheel a platform cannot load is never published
  as if it could.

`smoke.yml` keeps a job named `release-smoke`, which now delegates to this
workflow instead of repeating a matrix of its own. The smoke workflow therefore
exercises the same build the release uses, and a change to the build cannot
pass smoke while failing the release.

The sdist cardinality is asserted in two places: `verify-wheel-install` counts
the sdists it received, and `release.yml`'s `attest` job refuses to continue
unless exactly one is present. The redundancy is deliberate — the two checks
guard different boundaries, and the failure they prevent (two sdists, or none)
is silent otherwise. `build-linux` uploads `sdist/*.tar.gz` with
`if-no-files-found: error`, which rejects an empty set but not a second
archive, so it establishes presence rather than cardinality.

### The release workflow

`.github/workflows/release.yml` runs on `v*.*.*` tags, with
`cancel-in-progress: false` so a re-pushed tag queues behind the run it
replaces instead of interrupting an upload part-way through. GitHub keeps one
pending run beside the running one and replaces that pending run on a further
push; the replacement repeats the same idempotent reconciliation, so it reaches
the state the displaced run would have reached.

It has six jobs:

- `check-version` compares the tag with `crates/stilyagi-pyext/Cargo.toml` and
  with `pyproject.toml`, and derives the pre-release flag from the PEP 440
  label. It runs beside the build rather than before it, so a hosted check does
  not delay the paid build lane.
- `build-wheels` delegates to the reusable workflow.
- `attest` collects the built files, attests exactly those with
  `actions/attest-build-provenance`, and stages the Sigstore bundle under a
  run-unique name,
  `stilyagi-${GITHUB_REF_NAME}-run${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}`, so a
  second run adds a record rather than colliding with the first.
- `draft-release` creates the tag's release as a draft, or reuses one that
  already exists. On a first run it attaches the verified bundle and then the
  complete build to the draft before anything is published, and on every run it
  downloads the assets the Release already holds, verifies their provenance,
  and requires the retained set to hold every artefact this run built plus a
  bundle that attests those bytes. Each asset is pinned to this repository, to
  `release.yml` as the signer, and to the tag's ref.
- `publish-pypi` uploads through `pypa/gh-action-pypi-publish` under Trusted
  Publishing, with `skip-existing: true`, sending the retained build's bytes
  for every name PyPI lacks, and refuses to carry an asset whose verified
  record is absent or names other bytes.
- `publish-release` fills the release's gaps, verifies the provenance of
  everything it is about to attach, verifies both destinations hold the same
  bytes, re-reads the release's own attached bundle to confirm it covers every
  asset there, and only then edits the release from draft to published.

Every network call stays in the workflow's own `curl` and `gh` invocations. The
decisions live in `scripts/release_assets.py`, with the GitHub Release's upload
set in `scripts/release_github_upload.py`, the coverage check on the Release's
own bundle in `scripts/release_bundles.py`, and the retained build's
completeness rule in `scripts/release_retained.py`. The evidence is read by two
modules: `scripts/release_provenance.py` answers for `gh attestation verify`'s
printed records, and `scripts/release_sigstore.py` decodes a Sigstore bundle
into that same shape. `scripts/release_assets_cli.py` wraps them in the command
line the steps call. Those modules resolve no third-party code, because they
execute inside the job holding the PyPI token.

Cuprum's `release-telemetry` composite action is not adopted. It writes to a
sink cuprum owns and Stilyagi has none; the run's logs and its attached
provenance bundle are the release record this repository keeps.

### The PyPI name

The `stilyagi` project on PyPI already exists: version 0.1.0 of a Vale-style
packaging tool, uploaded by this repository's maintainer, with its Repository
URL pointing at `leynos/stilyagi`. It is the predecessor of this compiler, not
an unrelated squatter, so the name is reused rather than replaced.

Two consequences follow. The first release must be a version higher than 0.1.0,
because PyPI rejects a second upload of an existing filename and a 0.1.0
release would be skipped entirely by the idempotency check; `0.2.0` is that
release. And the old files stay on the project page forever — PyPI does not
allow deletion of a release's files — so the README names the earlier tool and
this compiler as its successor rather than pretending the page was always this
project.

### Canonical bytes

Each filename's canonical bytes are, in order of precedence:

1. the bytes PyPI already holds under that name;
2. the bytes an existing asset on the tag's GitHub Release holds; and
3. this run's freshly built and attested file, only when neither destination
   has the name.

Each destination receives only the names the index reports it lacks. Nothing is
overwritten: staging drops the names the index lists, `skip-existing` makes any
name the index failed to report a skip rather than a replacement, and
`gh release upload` is invoked without `--clobber`. When the release's asset is
the canonical source for a name PyPI lacks, the release's bytes are copied over
this run's rebuild and sent to PyPI, so the two destinations converge on one
byte string. A stale index can therefore send the upload step a name PyPI
already holds; `skip-existing` is what keeps that harmless, and the upload is
skipped rather than applied.

The release stays a draft until the two destinations are shown to agree and its
provenance is shown to cover it. `verify` requires identical digests for every
name; `check-bundle` then reads the `.sigstore.json` assets the release already
holds, decodes their DSSE payloads, and requires one verified statement to name
every asset's name and digest in the release's own listing. Coverage is checked
against the release as a consumer would see it, not against the run's local
records, because an asset attached outside this workflow would leave a local
check answering for bytes the release does not hold. A disagreement or an
uncovered asset leaves the release a draft, which is visible only to a token
that can write contents — a failed release is not a public one.

Decoding a bundle establishes what its signer *claimed*, not that the signer
said it: a statement edited after signing still decodes, and would then cover
whatever names it was edited to carry. Before coverage is judged, the step
therefore verifies each attached bundle with `gh attestation verify --bundle`,
which checks the envelope's signature offline and answers in the same record
shape the decoder reads. A bundle that does not verify attests nothing, and the
release stays a draft.

Verification is asked of a bundle as a whole, not of each asset separately.
Every asset a bundle names must verify against it, and a bundle that does is
the only kind copied into the directory coverage is then judged over. Asking
per asset instead would admit a release no signature covers: two bundles naming
one asset each both verify, and a third whose statement was edited to name both
decodes as covering, so the union of three documents would answer for a claim
none of their signers made. Coverage is asked of one statement for the same
reason, including across the JSON lines `gh attestation download` writes, since
two statements in one file are still two signatures.

The staged bundle is verified before it is uploaded, not only after. A release
asset cannot be replaced and `gh release upload` is invoked without
`--clobber`, so a bundle whose statement names the right digests while its
signature does not hold would reach the draft, fail the post-upload check, and
leave a tag no re-run can repair: the release already holds a bundle, so no
replacement is staged. Asking first keeps that bundle out of the draft. The
verifier hashes the file it is handed and cannot be asked about a name, so the
assets the release already holds are downloaded beside the staged files, and
every staged bundle is asked of that union — which is what the release holds
once the upload lands, and so what the bundle's statement must name.

The bundle is required once, not once per run, and it must *cover* what the
release holds. The first run of a tag attaches one only when its statement
names every digest the finished release will carry; a run whose assets come
from PyPI or from an earlier release has no such bundle because its own attests
its rebuild instead. A re-run attaches none: the release already records
provenance for the canonical bytes, and a run-unique bundle for a rebuild would
describe bytes the release does not hold. A release that cannot be covered is
not published; it is repaired by attaching the attestation for those exact
bytes from the repository's attestation store, which `gh attestation download`
writes in the JSON-lines form the reader accepts. That form is a file the two
readers split before either can use it: the download is one bundle per line, so
an operator attaches one line under a `.sigstore.json` name rather than the
whole file, whose lines neither reader parses as one document. The re-run's own
attestation is still written to that store either way.

Coverage is asked of one statement, so a release whose names all came from one
earlier run is repairable from the store: `gh attestation download` returns
that run's own statement for those digests, so one line covers the whole
release and the repair above applies unchanged. A **mixed** release — one whose
names come from two runs — has no such statement. The workflow therefore
prevents it rather than pretending to repair it.

#### The tag's build is retained before it is published

The rule is a requirement on the workflow: **a tag's release is published from
one build, and that build is retained on the tag's GitHub Release before PyPI
receives anything.** The first run of a tag creates the draft Release and
attaches the complete, attested build — every wheel, the sdist, and the
verified Sigstore bundle — in `draft-release`, which `publish-pypi` already
waits on. Only after that upload succeeds does any byte reach PyPI. A later run
of the tag attaches nothing: it downloads the retained set, verifies each
asset's provenance against this repository, workflow, tag and runner policy, and
`stage_pypi` sends those bytes for every name PyPI lacks.

The Release is a better retention store than a workflow artefact. GitHub keeps
Actions artefacts for 90 days by default and allows at most 90 for a public
repository, while a tag can legitimately be re-run after that window; a Release
asset does not expire, and `gh release upload` without `--clobber` makes the
retained name immutable. The release therefore *is* the tag-to-build record the
recovery mechanism needs: its assets are the build, its bundle is the
attestation, and the tag names both.

Retention also supplies the evidence that no longer depends on PyPI's index.
Publication of a tag begins only after the retain step, so a Release that holds
anything means an earlier run has begun; a genuine first release is the only
state in which neither destination holds anything. `stage_pypi` refuses to add
a name from this run's rebuild when either PyPI's index lists another of the
tag's names *or* the Release holds anything at all
(`_refuse_rebuild_beside_an_earlier_build`). The second condition is what
closes the stale-index gap: a cached index that omits every name, and a 404,
both leave the Release's own holdings intact, so they can no longer license a
rebuild.

`draft-release` checks the run's build matches the retained build before
handing it on (`release_assets_cli require-retained`): the run's distribution
set must equal the Release's retained distributions, and the Release must hold
a provenance bundle, or the run fails before PyPI is touched. Equality is the
rule rather than containment because the staging and final comparison are asked
of the run's names: a retained distribution this run did not build would never
reach PyPI or be compared, and the Release could publish while PyPI lacked it.
A re-pushed tag whose matrix or artefact list changed therefore fails closed; a
tag's release is built once. The bundle is uploaded before the distributions,
so either interruption is visible to that check: a bundle without every
distribution fails the name test, and distributions without the bundle fail the
bundle test. `draft-release` then verifies the retained bundle against the
retained distributions (`release_assets_cli check-bundle`); a bundle that does
not attest those bytes stops the run too. A partial retention is the one state
retention cannot repair automatically, and it fails closed with PyPI still
empty. Its repair depends on what PyPI holds. If PyPI holds none of the tag's
names, nothing has been published: delete the incomplete draft and re-run the
tag, because the workflow never uploads before retention completes. If PyPI
holds some names, the workflow cannot have produced that state itself — it
attaches the complete set and verifies the bundle before uploading — so the
draft was damaged after publication began. An operator can attach PyPI's bytes
for the names it holds to the draft and re-run; a name held by neither
destination has no recoverable bytes, so that tag cannot be completed and a new
version is the only route.

`stage_pypi` also compares every PyPI-listed tag name's digest with the
retained build's before it deletes or copies anything. A manual upload, or an
earlier partial upload whose draft was deleted and rebuilt, can leave PyPI
holding the same name with different bytes; carrying the remaining names would
then complete a pair from two builds. A mismatch is refused, because a
published filename can never be replaced and the later destination comparison
would arrive only after that upload.

The guard's predicate is provenance, not count. A run that fills a gap from the
Release sends bytes an earlier run built and signed (`Source.GITHUB`); a run
that fills it from its own rebuild sends bytes no destination has seen
(`Source.LOCAL`). The first is the legitimate carry and proceeds; only the
second is refused. Every reachable clean state — a first release, a clean
re-run, a gap filled from PyPI or from the Release — plans no `LOCAL` upload at
all, and is unaffected.

A stale index is no longer a safety problem, but it can still be a visible
failure. `publish-release` runs after `publish-pypi` and refuses to fill a
Release gap from a name the index omits, because it cannot fetch bytes it
cannot address. With the retained build that gap does not exist on a healthy
tag, so the refusal only fires when the destinations genuinely disagree; the
tag stays a draft and the operator re-runs once the index is fresh.

Bit-reproducible builds are not the answer and are not assumed: identical bytes
would let a rebuild stand in for a carried one, but nothing in this pipeline
establishes reproducibility, and the guarantee would have to be proved
separately before it could be relied on.

### Provenance of carried bytes

A digest reported by an API proves only that a destination holds those bytes
now. It says nothing about who built them, and a re-pushed tag's earlier bytes
were built by an earlier run at an earlier commit. Both directions therefore
verify, and refuse rather than warn:

- **Release to PyPI.** `draft-release` runs `gh attestation verify` on every
  asset it downloaded, naming the repository, the `release.yml` signer, the
  tag's ref, and refusing self-hosted runners. `publish-pypi` then requires the
  verified record to name exactly the bytes it is about to send.
- **PyPI to Release.** `publish-release` runs the same verification on every
  file in its upload set, because a gap is filled from PyPI's bytes and those
  may have been built by an earlier run too. The record must additionally name
  the commit the file was built from, so an attachment is always attributable
  to a revision even though it predates this run.

The commit is required rather than pinned to `github.sha`. Pinning it would
make every re-run of a tag fail on any file the first run published, which is
the normal case the reconciliation exists for; requiring attribution keeps the
guarantee that actually matters.

### Network isolation

Each release job holds a token only for the destination it writes to:
`publish-pypi` holds `id-token: write` for Trusted Publishing and
`contents: read`; `draft-release` and `publish-release` hold `contents: write`
and `attestations: read`, the latter for `gh attestation verify`, and no
`id-token`. The four publishing jobs — `attest`, `draft-release`,
`publish-pypi` and `publish-release` — check out with
`persist-credentials: false` and a sparse checkout of `scripts/`, so no job
carries a credential it does not need and none fetches more of the tree than it
runs. `check-version` is the exception: it reads manifests at the tree's root,
so it takes the whole tree, and it repeats `smoke.yml`'s choice of
`persist-credentials: false`. `smoke.yml` names that setting too, and takes the
whole tree because its coverage step compares against a baseline.

## Options considered

### Option A: Publish with `maturin publish` and `uv publish`

`maturin publish` builds and uploads in one step, and `uv publish` uploads an
existing directory. Both are simpler than what was adopted, and both are
rejected for the same two reasons: neither signs a PEP 740 attestation under
Trusted Publishing, and neither reconciles an existing release. A re-run would
fail on the first already-published filename, and the GitHub Release would not
be mirrored at all.

### Option B: Publish only wheels

This was the shape `smoke.yml` implied. It is rejected because it denies
source-based packagers a supported path, and because the sdist is the artefact
that proves the Rust build is reproducible from source rather than only
shippable from a prebuilt wheel.

### Option C: Delete and recreate the release on every run

Recreating the release would make a re-run converge trivially. It is rejected
because it discards the previous run's attestation bundle and makes the
release's notes and asset history churn on every attempt. Reuse-with-gap-fill
keeps the first published bytes canonical and leaves the attached bundle alone.

## Consequences

- A failed release is repaired by re-running the same tag, not by inventing a
  new version. The queued run publishes from the build retained on the Release,
  so a partial PyPI upload converges on that build rather than mixing two. The
  one state that cannot be repaired automatically is an incomplete retention,
  which fails closed before PyPI is touched.
- The canonical byte for a name is decided by the destinations, not by the
  build, so the pipeline must be able to read PyPI's index and the release's
  assets before it can decide anything. `publish-release` reads both as their
  own steps, immediately before the step that stages them, and never inside it.
  `publish-pypi` writes to one destination only: it reads PyPI's index itself
  and takes the release's assets, with their verified provenance, from the
  snapshot `draft-release` uploaded, so a name it skips and a byte it carries
  are both established against a listing taken before this run could change
  either.
- The Release is populated before PyPI: `draft-release` attaches the complete
  build and `publish-pypi` waits on it, so every byte PyPI receives is the
  retained build's. `publish-release` runs only after `publish-pypi`, so a
  Release gap left by later damage is filled from bytes PyPI holds. Reversing
  that ordering would let the Release carry bytes PyPI never saw.
- Because that ordering holds, a name PyPI's index omits after `publish-pypi`
  completes is a stale read rather than a new file: every artefact the run
  staged has been accepted by PyPI — sent by the upload, or skipped because
  PyPI already held the name — and PyPI's simple index is served from a cache.
  The pre-upload index proves nothing; on a first release it is empty. The
  evidence is the upload job's completion, not that earlier read. Staging
  refuses such a name instead of filling the gap from the run's rebuild. The
  refusal is decided from the later index alone, never from whether this run
  uploaded: the run that skipped the upload because the index already listed
  everything is the one in which a later omission has no upload of its own to
  explain it, so gating on an upload flag would leave exactly that case
  unguarded. Substituting the rebuild would be irreparable — a Release asset
  cannot be overwritten once published — so the job fails and the operator
  re-runs the tag once the index is fresh.
- The rule is asked of every name the release must carry, not only of the
  names the Release still lacks. A stale read can omit a name the Release
  already holds, and a guard scoped to the gap stays silent then: the remaining
  artefacts are staged and uploaded, the two destinations disagree only at the
  final comparison, and the upload has already been spent on a Release whose
  assets cannot be replaced. Scoping the refusal to the whole release is what
  makes the failure arrive while a clean retry is still possible.
- Two different failures are refused at the two ends of the pipeline, and the
  split is deliberate. `stage_pypi` refuses before an upload when either
  destination already evidences an earlier run and the missing part would come
  from this run's rebuild: no bytes move, so nothing can become irreparable.
  `publish-release` refuses before publication when the Release's own contents
  are not covered by a single statement. The first prevents the mixed state
  from both the index and the retained build; the second catches a Release that
  reached an inconsistent shape by some other route, and leaves it a draft.
- The release jobs carry a copy of the PyPI index fetch as a YAML anchor
  (`*fetch-index`), so the retry policy is written once and used twice. The
  runner's `curl` cannot report `%{num_retries}`, so the loop retries network
  errors, 429 and 5xx itself; a 404 is read as an empty index, because a
  project PyPI has never seen has no page. The index no longer decides whether
  a local rebuild may be published: the retained build on the Release does, and
  a 404 leaves that evidence intact.
- A tag whose `pyproject.toml` version disagrees with the tag fails at
  `check-version` and never reaches an upload.
- The sdist is built only on `x86_64`. It is platform-independent, so building
  it once is correct, and building it per-leg would produce two sdists with
  different bytes under the same name.

## References

- [Issue #229](https://github.com/leynos/stilyagi/issues/229) requested the
  release process.
- [`leynos/cuprum#488`](https://github.com/leynos/cuprum/pull/488) is the
  reference implementation.
- [ADR 0002](adr-0002-ratify-the-packaging-boundary.md) records the packaging
  boundary the release publishes.
- [ADR 0011](adr-0011-pinned-nightly-and-build-standard.md) records the build
  standard the release builds under.
