from venom.testing import TestCase


class ExampleTest(TestCase):
    def test_the_application_returns_a_successful_response(this):
        response = this.get('/')
        response.assertStatus(200)
