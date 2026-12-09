# Changelog

Every release of venom is listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/). Releases live on the branch of their line
(`0.x` now, `1.x` after 1.0) and each one is tagged, so any version can be installed,
read and patched:

    pip install "venom==0.0.1"
    git checkout v0.0.1

## [Unreleased]

### Fixed

- `response().view(name, data, status)` renders the view; it raised an error for any status.

## [0.0.1] - 2026-12-09

The first release. The framework.

[Unreleased]: https://github.com/Laozofficial/venom/compare/v0.0.1...0.x
[0.0.1]: https://github.com/Laozofficial/venom/releases/tag/v0.0.1
