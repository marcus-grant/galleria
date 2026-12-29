# Testing Documentation

This directory contains documentation for the Galleria testing infrastructure and patterns.

## Testing Overview

Galleria uses pytest with a comprehensive test suite focused on:
- **Unit tests** for individual services and functions

## Key Testing Commands

```bash
# Run all tests
uv run pytest

# Run specific test file with verbose output
uv run pytest test/test_filename.py -v
```

## Test Structure

```
test/
  asset/            # The packaged gallery stylesheet
  command/          # Command layer tests
  config/           # Configuration tests
  debug/            # Debug tooling tests
  hook/             # The git hooks and the recipe that installs them
  models/           # Data model tests
  script/           # Developer script tests
  services/         # Service layer tests
  template/         # Template rendering tests
  vendor/           # Pin tests for vendored files
  conftest.py       # Shared helpers, git helpers and `repo` included
  test_fixture.py   # The committed fixture collection stays valid
```

`run`, `git` and `head` in `conftest.py` are for tests that run real git.
The `repo` fixture beside them gives such a test a temporary repository.

## Fixture Collection

`fixture/collection/`, beside `test/`, is a committed six-photo
collection: a manifest and six tiny JPEGs.
`just clean-install` builds it through the installed `galleria` script,
and `test/test_fixture.py` keeps the manifest and its files in step.
It is also meant for the dev loop, as a small collection to build and
look at.

See [doc/CONTRIBUTE.md](../CONTRIBUTE.md) for development workflow and testing requirements.