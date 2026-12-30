# Galleria changelog

Most recent first.
Pre-split history is archived under [changelog/](changelog/).

## 2026-12-30

### fix/guest-photos

Images derived before this change keep their old rotation and colors
until they are derived again.

- Derived images are upright.
  - The source's EXIF orientation is applied, and no tag is written.
  - A photo with damaged EXIF data still derives.
- Transparent and palette images derive to every format.
  - Transparent areas become white in JPEG and stay clear in WebP.
  - 16-bit grayscale is scaled to 8 bits instead of clipped to white.
- Derived images keep the original's colors.
  - An RGB source's color profile is copied unchanged.
  - Grayscale and CMYK sources with a profile are converted to sRGB.
  - CMYK without a usable profile becomes plain RGB.
  - A profile that is unreadable or does not match is dropped.
- Photos without a known time come last, ordered by key.
  - A time from the source "filesystem" or "unknown" is not known.
  - `mtime` no longer orders anything.
  - `Pic.taken_at` holds the rule, and both sorts use `capture_order`.
- Grid pages are titled by their collection, not "Wedding Gallery".
- Template marker comments name `src/galleria/template/`.

## 2026-12-29

### chr/quality-gate

- Git hooks in `hook/`, activated once per clone by `just setup`.
  - `pre-commit` refuses a commit on `main` or with a failing `just check`.
  - `commit-msg` enforces the message format in CONTRIBUTE.
  - The test suite fails in a clone where the hooks are not active.
- CI on GitHub Actions for every push to a branch other than `main`.
  - It runs `just check`, `just clean-install`, and the message check.
  - `script/check_message.py` runs `commit-msg` on each new commit.
- `.claude/` is ignored by git, and so by ruff.
- Git test helpers and a `repo` fixture added to `test/conftest.py`.
- Per-PR review documented beside the existing workflows.
  - CONTRIBUTE: git hooks and CI, and which workflow is in use.
  - QA: the roles, the run, and visual review.
  - The documentation and testing READMEs.
- Hooks, message check, and workflow ported from normpic at 3dda901.

## 2026-11-25

### ft/gallery-styling

- Tailwind removed.
  - The CDN script tag and every utility class are gone.
  - No page references an external host by default, and a test pins it.
- Pico 2.1.1 vendored as package data with its license.
  - Its version and content code are recorded in `pico.json`.
  - A test hashes the packaged file against the recorded code.
- Stylesheets emitted content-addressed beside the pages and linked.
  - `pico-CODE.css` and `gallery-CODE.css`, Pico first.
  - Templates receive the name map as `asset`, plus `asset_base`.
  - Naming and pruning is shared in `services/artifact.py`, which the
    grid index uses too.
- `stylesheet_url` config field links a stylesheet verbatim in place of
  the emitted one.
  - Default None; no CLI option.
- BEM blocks replace the utility classes.
  - Grid and cell, navbar, pager, button, button group, and frame.
  - Colors, spacing, and sizes are custom properties on `:root`.
- Per-photo page and pagination restyled.
  - The photo sits on a fixed stage that fits the viewport.
  - Previous, next, back, original, and download are buttons.
  - The no-JS pager shows the page position; the scroll script finds it
    by `[data-pagination]` and hides it with the `hidden` attribute.
  - Pico is pinned to its light theme, and the root paints the page
    background.
- Phones show 3 grid columns, up from 2.
  - Column counts are 3, 4, and 6, all dividing 12; page sizes should
    be multiples of 12.
- Clean-install check builds a committed fixture collection.
  - It runs the installed `galleria` script from outside the repository.
  - It asserts outputs, installed package files, and Pico provenance.
  - It removes stale `build/` and `src/galleria.egg-info` first.
  - The fixture lives at `fixture/collection/`.
- `script/vendor_pico.py` and `just vendor-pico VERSION`.
  - It verifies the registry integrity hash before installing.
- Documentation updated for the above.
  - CONTRIBUTE: the clean-install check, the file rule, vendored files.
  - The architecture and testing READMEs.

### Separate Chore Commit

- Version 0.0.6, releasing ft/gallery-styling.
- chr/review-cleanup queued first from the branch review.

## 2026-11-19

### main

- `galleria` console script declared as `galleria.cli:cli`.
  - A tool install now provides the `galleria` command.
- `pyright` declared in the dev group and pinned by the lock.
  - `uv run pyright` resolved it from outside the project before.
- Version 0.0.5.

## 2026-11-18

### chr/orphaned-module-removal

- Producer chain and root-level settings removed, with their tests.
  - EXIF extraction, filename generation, S3 storage, and photo validation.
  - The processing pipeline and root-level `settings.py`.
- `serve`, the dev server, and static assets removed with their tests.
- Unused runtime dependencies dropped.
  - `exifread`, `python-dotenv`, `boto3`, and `markdown`.
  - `pydantic` and `timezonefinder`.
- Unused dev dependencies dropped.
  - `piexif`, `moto`, and `watchdog`.
  - `pyfakefs`, `pytest-mock`, and `pytest-cov`.
- Clean-install check added as a pre-submission and pre-release requirement.
  - Run it with `just clean-install`.
  - It installs non-editable in isolation, then runs `build --help`.
  - It forces a rebuild, since uv caches wheels for local paths.
- Documentation for removed code deleted.
- Pytest `pythonpath` narrowed to `src`.

## 2026-11-17

### ft/lazy-scroll

- Infinite scroll on the thumb grid for page 1 and index.
  - Without JavaScript nothing changes; pages 2 and up always paginate.
  - `build` writes `grid-index-CODE.json`, the full record keys in
    page order, named by a b3c32 code prefix and replacing any prior
    one.
  - Page 1 carries the index name, load-ahead viewports, and page size
    as data attributes, plus a `<template>` cell rendered by the
    `pic-cell` include from a sentinel record.
  - An inline module script clones that cell per key as the grid end
    nears, hides pagination only after the index loads, and leaves
    the no-JS path on any failure.
- New `Config` tunables with program defaults: `load_ahead_viewports`
  and `artifact_name_length`.
- Grey placeholder behind loading thumbs; alt text hidden visually.
- First inline style block: a token layer and BEM rules.
- b3c32 floor raised to 0.0.3 for its streaming API.
- Config defaults accessed through the `default` module.
- Accepted in a browser on the real 645-photo collection.
- Version 0.0.4.

## 2026-08-31

### ft/static-gallery

- Static gallery rendered from filled records.
  - Pages of `PAGE_SIZE` (96) at `gallery/COLLECTION/pageN.html`,
    `index.html` a byte copy of `page1.html`, prev and next links.
  - Per-photo pages at `gallery/COLLECTION/pic/STEM.html`: display
    rendition, view-original and download links, prev and next.
  - Grid cells link the per-photo page and show the thumb by relative
    path; no URL is composed in a template.
  - Filled `Pic` paths carry their kind; `rendition_href` composes
    `pics/COLLECTION/PATH`; aliases resolve to real files.
  - Renderer loads templates package-relative; `settings`,
    `s3_storage`, `PICS_BASE_URL`, `index.j2.html`, and
    `site_generator.py` removed.
  - Accepted on the real 645-photo collection in a browser.

## 2026-08-28

### main

- Pin collection_root resolution against the manifest directory in tests.

### ft/rendition-model

Make derived renditions configurable and produce them.

- Added `Derivation`, an ordered enum naming the four rendition
  classes.
  Ordering answers what an absence means: deeper than a present
  rendition generates, shallower aliases, since fidelity only
  reduces.
- Added `RenditionSpec` and `Format`, carrying format, maximum
  dimension, and quality.
  Progressive JPEG is a format rather than an encoder flag, so
  swapping it is a configuration change.
  Format strings coerce case, dots, and separators.
- Widened `PicRenditions` to four renditions and froze it, so a
  filled record replaces a sparse one rather than being mutated.
  Its pairing key is now extensionless, which lets a collection hold
  mixed formats and a derived rendition be `.webp` while its source
  is `.jpg`.
- `taken_at` now reads the shallowest rendition carrying a timestamp
  at any depth.
  A derived rendition cannot invent EXIF, so a timestamp is evidence
  of provenance rather than of depth.
- Added `derive_rendition`, encoding one source per spec, and
  `derive_absences`, filling one record from its shallowest present
  rendition.
  Every derivation reads that source, never a derivative.
- Added `DeriveError`, carrying both paths, the spec, and the cause.
- Added the `derive` command, warning per photo and continuing rather
  than failing a run for one unreadable source.
- Fixed `collection_root` resolution: a relative root now resolves
  against the manifest's own directory.
  Production manifests write it relative, and every photo was skipped
  before this was found.
- Registered `validate`, which existed but was unreachable, and
  removed a duplicated tail that echoed its summary twice.
- Added `b3c32` for derived rendition hashes, with a conformance
  canary.

Acceptance: 645 photos, both manifests, 1290 renditions at 70M in
6m33s, nothing skipped.
Display was correctly not derived, since it was manifested.

## 2026-08-25

### ft/cli-config

Give Galleria the interface its caller invokes it through.

- Added a frozen `Config` carrying the manifest paths and the output
  directory, constructed at the CLI boundary and passed down rather
  than reached for as global state.
- Added a program-default layer in `galleria/config/default.py`.
  Overrides layer over it, with an unset CLI option treated as absent.
- Settled that inputs have no defaults and outputs do.
  A wrong input guess reads the wrong collection silently; a wrong
  output guess writes a directory you delete.
  `OUTPUT_DIR` defaults to `_build`.
- Raised `MissingConfigError` when neither manifest is configured.
  Either variant alone builds, so either alone validates.
- Widened `merge_variants` to accept an absent variant manifest.
- Added `resolve_inputs`, shared by both commands: it resolves
  config, reads the manifests config names, and reports through the
  CLI rather than raising into its caller.
- Added the `validate` command.
  Quiet on success with one line naming the collection and pic count;
  non-zero and named on failure.
- Gave `build` the shared manifest options and `--output-dir`, and
  had it resolve its inputs before building.
- Settled that each stage validates its own outputs and trusts its
  inputs.
  Checking that manifested files exist is NormPic verifying its own
  output, done a second time by a consumer that did not write them.
- Deleted `photo_metadata.py` and its tests.
  The manifest supersedes the metadata service it wrapped.
- Centralized the `Pic` test factory, which two modules held copies
  of.

## 2026-08-24

### ref/module-layout

Move the source tree under a package and replace the entry point.

- Moved `src/` to `src/galleria/` so the package name matches the
  project name.
  Imports, patch targets, and hardcoded path literals follow.
- Replaced `manage.py` with `galleria/cli.py` and
  `galleria/__main__.py`.
  Invocation becomes `python -m galleria`, and the Justfile recipes
  and development server subprocess follow.
- Added a setuptools build backend and package discovery, with an
  editable install so the package resolves outside the test suite.
  No console script and no distribution metadata: the package is
  importable, not yet distributable.
- Rewrote `doc/command/README.md` for the current command surface.
- Moved `doc/deployment/`, `doc/guides/bunnycdn-setup.md`, and
  `doc/command/collection-stats.md` to `salvage/`.
  Deployment and CDN work is owned by the composer project.
- Recorded the production rendition values before the settings module
  holding them is removed: web variants at 2048x2048, thumbnails at
  400x400, quality 85 for both JPEG and WebP.

The suite is unchanged at 254 passed and 3 skipped, matching the
baseline taken before the move.

### ft/manifest-reader-v01

Read NormPic manifests and merge variants into renditions.

- Added `read_manifest`, building typed records from one manifest.
  Timestamps parse at read time and an absent `collection_root`
  defaults to the current directory.
- Refused a manifest outside the supported major.minor, accepting any
  patch level within it.
- Refused a timestamp carrying a numeric offset rather than `Z`, per
  the contract's canonical form.
- Added `merge_variants`, pairing on `relative_path` and ordering by
  capture time across both manifests.
- Renamed the manifested variants from full and web to original and
  display.
  Original is accurate for an untouched source, and marcustack's
  routing prefixes should follow.
- Settled that both variant manifests share one `collection_name`,
  distinguished by their roots rather than by name.
- Verified against the production collection: 645 pics, pairing
  645/645, none falling back to `mtime`, ordering monotonic.

Manifest errors are typed: `ManifestError` carries the manifest path,
with `MissingField`, `UnsupportedVersion`, and `MalformedField` under
it.

## 2026-08-17

Migrated to a new remote and brought the gate to green.

- Repository moved from `static-gallery` to `galleria`.
- Ruff clean from 112 findings, pyright from 152, both now zero.
  Most cleared by moving producer-side modules out of the tree; the
  rest were unused imports, dead locals, and genuine typing errors.
  Findings in code the config rework removes are suppressed with the
  reason stated above the directive.
- Suite down from 85 seconds to under 7, and from 342 tests to 207.
  A single module accounted for 44 of those seconds.
- Added `salvage/`, holding modules pulled out of the tree pending a
  decision, with an inventory in its README.
  It is excluded from linting, type checking, and test collection.
  The former `deleteme-normpic-modules` buffer is tracked under it for
  the first time.
- Documentation for salvaged modules moved with them and was removed
  from the indexes.
- Added a `Justfile`, whose `check` recipe runs the gate in order.
- Consolidated pytest configuration into `pyproject.toml` and added
  pyright configuration so it resolves the project environment.

## 2026-08-15

### Documentation reorganization

- Rewrote `doc/CONTRIBUTE.md` to the current ecosystem standard.
- Split verification into `doc/QA.md`.
- Moved planning documents under `doc/plan/`: TODO and ROADMAP.
- Deleted the duplicate v0.1 plan, which had drifted from TODO.
- Consolidated changelog archives under `doc/changelog/`, split by
  version rather than by date.
- Archived all pre-split history as `doc/changelog/v0.0.md`.
- Rewrote `doc/README.md` as an index with a Related projects section.
