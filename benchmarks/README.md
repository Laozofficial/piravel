# Laravel versus Venom

The same five endpoints built once in Laravel and once in Venom, run in containers with the same
limits against the same PostgreSQL server. The published results are at
[venom.twelveai.app/benchmarks](https://venom.twelveai.app/benchmarks).

## What is compared

| Stack | How it runs |
| --- | --- |
| Venom | uvicorn with 4 workers |
| Laravel Octane | Swoole with 4 workers, OPcache on |
| Laravel PHP-FPM | nginx with 16 PHP-FPM workers, OPcache on |

Every app gets 2 CPUs and 1 GB of memory, has debug off and its caches built (`venom optimize`,
`php artisan optimize`), and reads 1,000 seeded users from its own database.

| Endpoint | What it does |
| --- | --- |
| `/api/plaintext` | A controller returns a string. |
| `/api/json` | A controller returns a small JSON object. |
| `/api/db` | One user found by a random id through the ORM, returned as JSON. |
| `/api/users` | Twenty users through the ORM, returned as JSON. |
| `/page` | Twenty users rendered in a template that extends a layout. |

## Run it

You need Docker and Python 3.11 or newer.

```shell
cd benchmarks
python run.py --rounds 3 --seconds 15 --warmup 5
```

The script builds the three apps, loads each endpoint with `wrk` (2 threads, 64 connections) from a
container on the same Docker network, and writes `results/results.json`. Each figure is the middle
of the measured rounds. Close anything heavy before you start, since every stack shares your machine.

When you are done:

```shell
docker compose down -v
```

## Reading the numbers

- Absolute figures depend on the machine. Only the comparison between stacks carries over.
- PHP-FPM boots Laravel and opens a database connection on every request. That is Laravel's default
  and how most Laravel apps are hosted, so it is measured as it ships.
- PostgreSQL runs with `max_connections=300` for every app. Venom keeps one connection per worker
  thread, which is more than the default of 100 under this load.
- The `.env` files here hold values for these throwaway containers only.
