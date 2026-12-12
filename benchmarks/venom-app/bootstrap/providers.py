"""Service providers to load, in order.

Installed packages add their own first, as Laravel's package discovery does: venomorm brings
venomorm.venom.DatabaseServiceProvider, which connects config/database.py. To use another ORM,
turn it off and list that ORM's provider here: dontDiscover = ['venomorm']
(make:model, make:migration and the other ORM generators write VenomORM code, so they stop working)
"""

providers = [
    'app.Providers.AppServiceProvider',
]
