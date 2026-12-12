from venom import Hash, Str, now
from venomorm import Factory, fake


class UserFactory(Factory):
    """User.factory().create() makes a user whose password is 'password'."""

    password = None

    def definition(this) -> dict:
        # Hashing is slow on purpose, so every fake user shares one hash
        if UserFactory.password is None:
            UserFactory.password = Hash.make('password')
        return {
            'name': fake().name(),
            'email': fake().unique().safeEmail(),
            'email_verified_at': now(),
            'password': UserFactory.password,
            'remember_token': Str.random(10),
        }

    def unverified(this) -> 'UserFactory':
        """User.factory().unverified().create() makes a user who has not confirmed their email."""
        return this.state({'email_verified_at': None})
