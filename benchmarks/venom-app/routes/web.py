from venom import Route
from app.Http.Controllers import BenchController

Route.get('/page', [BenchController, 'page'])
