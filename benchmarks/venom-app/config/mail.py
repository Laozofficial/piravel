from venom import env

# Laravel's config/mail.php. MAIL_MAILER picks the mailer; log keeps every message in storage/logs.
config = {
    'default': env('MAIL_MAILER', 'log'),
    'mailers': {
        'smtp': {
            'transport': 'smtp',
            'host': env('MAIL_HOST', '127.0.0.1'),
            'port': env('MAIL_PORT', 2525),
            'encryption': env('MAIL_ENCRYPTION', 'tls'),
            'username': env('MAIL_USERNAME'),
            'password': env('MAIL_PASSWORD'),
        },
        'ses': {'transport': 'ses'},
        'postmark': {'transport': 'postmark'},
        'resend': {'transport': 'resend'},
        'mailgun': {'transport': 'mailgun'},
        'sendmail': {'transport': 'sendmail', 'path': env('MAIL_SENDMAIL_PATH', '/usr/sbin/sendmail -bs -i')},
        'log': {'transport': 'log', 'channel': env('MAIL_LOG_CHANNEL')},
        'array': {'transport': 'array'},
        'failover': {'transport': 'failover', 'mailers': ['smtp', 'log']},
        'roundrobin': {'transport': 'roundrobin', 'mailers': ['ses', 'postmark']},
    },
    'from': {
        'address': env('MAIL_FROM_ADDRESS', 'hello@example.com'),
        'name': env('MAIL_FROM_NAME', 'Example'),
    },
    # Markdown mail: the theme and where published components live (venom mail:publish)
    'markdown': {'theme': 'default', 'paths': []},
}
