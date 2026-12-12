from venom import env

config = {
    'driver': env('SESSION_DRIVER', 'file'),  # file, cookie, database or array
    'lifetime': env('SESSION_LIFETIME', 120),
    'expire_on_close': False,
    'files': 'storage/framework/sessions',
    'connection': env('SESSION_CONNECTION'),
    'table': env('SESSION_TABLE', 'sessions'),
    'lottery': [2, 100],
    'cookie': env('SESSION_COOKIE'),
    'path': '/',
    'domain': env('SESSION_DOMAIN'),
    'secure': env('SESSION_SECURE_COOKIE', False),
    'http_only': True,
    'same_site': 'lax',
}
