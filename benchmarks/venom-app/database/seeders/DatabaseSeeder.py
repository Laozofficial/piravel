from venom import public
from venomorm import DB, Seeder


class DatabaseSeeder(Seeder):
    @public
    def run(this):
        """One thousand users, the same rows the Laravel app seeds."""
        if DB.table('users').count() >= 1000:
            return
        DB.table('users').delete()
        rows = [{'name': f'User {number}', 'email': f'user{number}@example.com', 'password': 'not-a-real-hash',
                 'created_at': '2026-01-01 00:00:00', 'updated_at': '2026-01-01 00:00:00'}
                for number in range(1, 1001)]
        for start in range(0, 1000, 250):
            DB.table('users').insert(rows[start:start + 250])
