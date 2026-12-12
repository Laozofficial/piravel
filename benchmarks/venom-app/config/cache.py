from venom import env

config = {
    # The store Cache.get / Cache.put use when none is named: array, database, file, redis or null.
    'default': env('CACHE_STORE', 'file'),
    'stores': {
        'array': {'driver': 'array', 'serialize': False},
        'database': {'driver': 'database', 'connection': env('DB_CACHE_CONNECTION'), 'table': 'cache',
                     'lock_table': 'cache_locks'},
        'file': {'driver': 'file', 'path': 'storage/framework/cache/data'},
        'redis': {'driver': 'redis', 'connection': 'cache', 'lock_connection': 'default'},
        'null': {'driver': 'null'},
    },
    # Prepended to every key, so two apps can share one Redis or cache table.
    'prefix': env('CACHE_PREFIX', ''),
}
