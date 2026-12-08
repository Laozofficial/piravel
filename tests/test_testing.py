import unittest

from piravel.testing import TestCase

ROUTES = """
from piravel import Route, redirect

Route.get('/', lambda: '<h1>Welcome</h1>')
Route.get('/old', lambda: redirect('/'))
Route.post('/echo', lambda request: {'name': request.input('name')})
"""


def test_feature_testcase_runs_under_pytest(project):
    """Exercises piravel.testing the way a generated tests/Feature/ExampleTest.py would."""
    (project / "routes" / "web.py").write_text(ROUTES, encoding="utf-8")

    class ExampleTest(TestCase):
        def test_http_helpers(this):
            this.get("/").assertOk().assertSee("Welcome").assertDontSee("Goodbye")
            this.get("/old").assertRedirect("/")
            this.get("/nope").assertNotFound()
            this.postJson("/echo", {"name": "Ada"}).assertOk().assertJson({"name": "Ada"}).assertJsonPath("name", "Ada")
            this.withToken("abc").getJson("/nope").assertNotFound()

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ExampleTest)
    result = unittest.TextTestRunner(verbosity=0).run(suite)
    assert result.wasSuccessful(), result.failures or result.errors
