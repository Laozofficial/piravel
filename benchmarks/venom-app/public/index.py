"""The HTTP entry point, like Laravel's public/index.php.

    app          ASGI, for uvicorn: uvicorn public.index:app
    application  WSGI, for Apache mod_wsgi, Passenger and gunicorn
"""

from bootstrap.app import app as venomApp

app = venomApp.asgi()
application = venomApp.wsgi()
