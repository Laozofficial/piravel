from venom import env

# Third-party credentials. Socialite reads its providers from here: Socialite.driver('github').
config = {
    'github': {
        'client_id': env('GITHUB_CLIENT_ID'),
        'client_secret': env('GITHUB_CLIENT_SECRET'),
        'redirect': env('GITHUB_REDIRECT_URI', '/auth/github/callback'),
    },
    'google': {
        'client_id': env('GOOGLE_CLIENT_ID'),
        'client_secret': env('GOOGLE_CLIENT_SECRET'),
        'redirect': env('GOOGLE_REDIRECT_URI', '/auth/google/callback'),
    },
}
