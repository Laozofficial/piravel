from venom import env

config = {
    'defaults': {'guard': env('AUTH_GUARD', 'web'), 'passwords': 'users'},
    # Guard drivers: session, token, sanctum, jwt, passport, jwks, oidc, workos, auth0, clerk,
    # firebase, supabase, okta, keycloak, cognito.
    'guards': {
        'web': {'driver': 'session', 'provider': 'users'},
        'api': {'driver': 'sanctum', 'provider': 'users'},
    },
    'providers': {
        'users': {'driver': 'model', 'model': env('AUTH_MODEL', 'app.Models.User')},
    },
    'passwords': {
        'users': {'provider': 'users', 'table': 'password_reset_tokens', 'expire': 60, 'throttle': 60},
    },
    'password_timeout': 10800,
}
