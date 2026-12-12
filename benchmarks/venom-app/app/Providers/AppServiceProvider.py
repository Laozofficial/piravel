from venom import ServiceProvider, public


class AppServiceProvider(ServiceProvider):
    @public
    def register(this):
        """Bind things into the container. Runs before every provider has booted."""
        pass

    @public
    def boot(this):
        """Runs once every provider is registered. Gates, observers and macros go here."""
        pass
