import random

from venom import public, view
from app.Http.Controllers.Controller import Controller
from app.Models import User


class BenchController(Controller):
    @public
    def plaintext(this):
        return 'Hello, World!'

    @public
    def json(this):
        return {'message': 'Hello, World!'}

    @public
    def db(this):
        return User.find(random.randint(1, 1000))

    @public
    def users(this):
        return User.query().orderBy('id').limit(20).get()

    @public
    def page(this):
        return view('users', {'users': User.query().orderBy('id').limit(20).get()})
