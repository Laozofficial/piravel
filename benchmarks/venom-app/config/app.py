from venom import env

config = {
    'name': env('APP_NAME', 'Venom'),
    'env': env('APP_ENV', 'production'),
    'debug': env('APP_DEBUG', False),
    'url': env('APP_URL', 'http://localhost'),
    'timezone': 'UTC',
    'locale': 'en',
    'key': env('APP_KEY'),
}
