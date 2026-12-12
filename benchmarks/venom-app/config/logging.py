from venom import env

config = {
    'default': env('LOG_CHANNEL', 'stack'),
    'channels': {
        'stack': {'driver': 'stack', 'channels': ['single']},
        'single': {'driver': 'single', 'path': 'storage/logs/venom.log', 'level': env('LOG_LEVEL', 'debug')},
    },
}
