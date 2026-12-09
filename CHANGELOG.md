# Changelog

Every release of venom is listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/). Releases live on the branch of their line
(`0.x` now, `1.x` after 1.0) and each one is tagged, so any version can be installed,
read and patched:

    pip install "venom-framework==0.0.4"
    git checkout v0.0.1

## [Unreleased]

## [0.0.4] - 2026-12-09

### Added

- Optional route parameters: `Route.get('/users/{name?}', action)` answers `/users/ada` and `/users`; the
  action receives its default (or None). Typed ones work too: `{page:int?}`. `route()` leaves a missing
  optional parameter off, fills typed parameters, and puts extra parameters in the query string.
- API routes answer in JSON. Every route from `routes/api.py` counts as an API request
  (`request.isApi()`), so validation errors, `abort()`, authentication, authorization, throttling, 404s
  under `/api` and server errors all answer JSON there, with or without an Accept header.
- Carbon, Venom's own date class, gained real methods for every unit (`addDays`, `subWeeks`,
  `addQuarter`, `addCenturies`, ...), weekday arithmetic, `nthOfMonth` and friends, rounding,
  `average`, more comparisons (`isSameWeek`, `isMidnight`, `betweenIncluded`, ...), `diffInWeekdays`,
  `ago`, `fromNow` and more formats (`toW3cString`, `toRssString`, `toRfc7231String`).
- `Number`: format, percentage, currency, fileSize, forHumans, abbreviate, ordinal, spell,
  spellOrdinal, clamp, pairs, trim.
- More string helpers: `Str.doesntStartWith`, `doesntEndWith`, `numbers`, `repeat`, `transliterate`,
  `markdown`, `inlineMarkdown`, `toHtmlString`; fluent `classBasename`, `toDate`, `whenExactly`,
  `whenNotExactly`, `whenIs`, `whenIsAscii`.
- More helpers: `e`, `throw_if`, `throw_unless`, `transform`, `when`, `literal`, `once`,
  `object_get`, `secure_url`, `secure_asset`, `windows_os`, `policy`, `dump` and `dd`.

### Changed

- `venom make:model` no longer writes `fillable = []`: with venom-orm 0.0.2 a model takes its columns
  and their casts from the migration unless it sets `fillable` or `guarded`.
- Requires venom-orm 0.0.2 and venom-fang 0.0.3. Fang templates are `.fang.html`; `.fang.php` is no
  longer found.

## [0.0.3] - 2026-12-09

### Added

- Every `ctx` type can be injected. The twelve that were reserved now resolve: `ctx.Params` (route
  parameters), `ctx.Files` (uploads), `ctx.View` (make, first, exists, share), `ctx.Validator`
  (make, validate), `ctx.Url` (to, route, asset, current, full, previous, root), and `ctx.Cache`,
  `ctx.Db`, `ctx.Events`, `ctx.Log`, `ctx.Mail`, `ctx.Queue` and `ctx.Storage`, which are their
  facades, so fakes apply to them too.
- Helpers from Laravel's helpers page: the path helpers (`base_path`, `app_path`, `config_path`,
  `database_path`, `lang_path`, `public_path`, `resource_path`, `storage_path`), `asset` (with
  `ASSET_URL`), `to_route`, `request`, `app`, `blank`, `filled`, `value`, `with_`, `optional`,
  `tap`, `retry`, `rescue`, `report`, `info` and `logger`. Views also receive `asset`, `blank`,
  `filled` and `optional`.

## [0.0.2] - 2026-12-09

### Fixed

- Forms that post `_method` (what `@method('PUT')` and `@method('DELETE')` write) reach the PUT, PATCH
  and DELETE routes, in urlencoded and multipart forms; they answered 405. The `X-HTTP-Method-Override`
  header works the same way for API clients, and `request.method` reports the spoofed method.

## [0.0.1] - 2026-12-09

The first release. The framework. `response().view(name, data, status)` renders the view with any status.

[Unreleased]: https://github.com/Laozofficial/venom/compare/v0.0.4...0.x
[0.0.4]: https://github.com/Laozofficial/venom/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/Laozofficial/venom/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/Laozofficial/venom/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/Laozofficial/venom/releases/tag/v0.0.1
