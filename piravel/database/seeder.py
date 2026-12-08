class Seeder:
    """Extend and implement run(). `piravel db:seed` arrives with piravel-orm."""

    def run(this) -> None:
        pass

    def call(this, *seeders: type["Seeder"]) -> None:
        for seederClass in seeders:
            seederClass().run()
