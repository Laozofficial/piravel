from venom import env

config = {
    # sync runs jobs right away; database and redis need `venom queue:work` running.
    'default': env('QUEUE_CONNECTION', 'sync'),
    'connections': {
        'sync': {'driver': 'sync'},
        'database': {'driver': 'database', 'connection': env('DB_QUEUE_CONNECTION'), 'table': 'jobs',
                     'queue': 'default', 'retry_after': 90, 'after_commit': False},
        'redis': {'driver': 'redis', 'connection': 'default', 'queue': 'default', 'retry_after': 90,
                  'block_for': None, 'after_commit': False},
        'null': {'driver': 'null'},
    },
    # Where jobs that ran out of tries are kept. `venom queue:failed` lists them.
    'failed': {'driver': 'database', 'database': env('DB_CONNECTION'), 'table': 'failed_jobs'},
}
