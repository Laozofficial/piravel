from venom import env

config = {
    # The disk Storage.put / Storage.get use when none is named.
    'default': env('FILESYSTEM_DISK', 'local'),
    'disks': {
        'local': {'driver': 'local', 'root': 'storage/app/private', 'serve': True, 'throw': False},
        'public': {'driver': 'local', 'root': 'storage/app/public', 'url': env('APP_URL', 'http://localhost:8000') + '/storage',
                   'visibility': 'public', 'serve': True, 'throw': False},
        's3': {'driver': 's3', 'key': env('AWS_ACCESS_KEY_ID'), 'secret': env('AWS_SECRET_ACCESS_KEY'),
               'region': env('AWS_DEFAULT_REGION', 'us-east-1'), 'bucket': env('AWS_BUCKET'), 'url': env('AWS_URL'),
               'endpoint': env('AWS_ENDPOINT'), 'use_path_style_endpoint': False, 'throw': False},
    },
    # `venom storage:link` creates these links, so files on the public disk are reachable from the web.
    'links': {'public/storage': 'storage/app/public'},
}
