from venom import Artisan


# Closure commands. Class-based ones live in app/Console/Commands (venom make:command).
@Artisan.command('inspire')
def inspire(command):
    command.comment('Simplicity is the ultimate sophistication.')


# Scheduled tasks run when cron calls `venom schedule:run` once a minute
# (or while `venom schedule:work` is running in development). Uncomment to try:
#
# from venom import Schedule
#
# Schedule.command('inspire').hourly()
