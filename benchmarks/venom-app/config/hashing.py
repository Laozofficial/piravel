from venom import env

# pbkdf2 needs nothing installed; bcrypt and argon2 come from venom-auth[bcrypt] / [argon2].
config = {
    'driver': env('HASH_DRIVER', 'pbkdf2'),
    'pbkdf2': {'iterations': env('PBKDF2_ITERATIONS', 600000)},
    'bcrypt': {'rounds': env('BCRYPT_ROUNDS', 12)},
    'argon2': {'memory': 65536, 'threads': 1, 'time': 4},
}
