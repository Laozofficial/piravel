from venom import Route
from app.Http.Controllers import BenchController

# Every route in this file is prefixed with /api and uses the api middleware group.

Route.get('/plaintext', [BenchController, 'plaintext'])
Route.get('/json', [BenchController, 'json'])
Route.get('/db', [BenchController, 'db'])
Route.get('/users', [BenchController, 'users'])
