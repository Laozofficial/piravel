"""Laravel's authorization helpers: this.authorize() in controllers, user.can(), and @can in views."""

from starlette.testclient import TestClient

from venom_auth import GenericUser
from venom.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def project_with_posts(project):
    write(project, "app/Http/Controllers/PostController.py", """
from venom import view
from venom.foundation.controller import Controller

POSTS = {1: {'title': 'Public', 'draft': False}, 2: {'title': 'Secret', 'draft': True}}


class PostController(Controller):
    def show(this, id: int):
        post = POSTS[int(id)]
        this.authorize('read', post)
        return view('posts.show', {'post': post})

    def forSomeoneElse(this, id: int):
        this.authorizeForUser({'name': 'editor'}, 'edit', POSTS[int(id)])
        return 'edited'
""")
    write(project, "routes/web.py", """
from venom import Gate, Route
from app.Http.Controllers.PostController import PostController

# Guests reach a gate whose user parameter has a default, as in Laravel
Gate.define('read', lambda user=None, post=None: not post['draft'])
Gate.define('edit', lambda user=None, post=None: user is not None and user['name'] == 'editor')
Gate.define('delete', lambda user=None, post=None: False)

Route.get('/posts/{id}', [PostController, 'show'])
Route.get('/posts/{id}/edit', [PostController, 'forSomeoneElse'])
""")
    write(project, "resources/views/posts/show.fang.html",
          "{{ $post['title'] }}"
          "@can('read', $post) | readable@endcan"
          "@cannot('delete', $post) | not deletable@endcannot"
          "@canany(['delete', 'read'], $post) | some@endcanany"
          "@can('delete', $post) | deletable@elsecan('read', $post) | else readable@endcan")
    return TestClient(Application(project).asgi(), raise_server_exceptions=False)


def test_controller_authorize_allows_or_answers_403(project):
    http = project_with_posts(project)
    allowed = http.get("/posts/1")
    assert allowed.status_code == 200
    assert allowed.text == "Public | readable | not deletable | some | else readable"
    assert http.get("/posts/2").status_code == 403


def test_authorize_for_user_asks_about_that_user(project):
    http = project_with_posts(project)
    assert http.get("/posts/1/edit").text == "edited"


def test_users_can_and_cannot():
    from venom import Gate

    Gate.define("publish", lambda user, post=None: user.role == "editor")
    editor, reader = GenericUser({"id": 1, "role": "editor"}), GenericUser({"id": 2, "role": "reader"})
    assert editor.can("publish") and not editor.cannot("publish")
    assert reader.cannot("publish") and reader.cant("publish")
    assert editor.canAny(["publish", "nothing"]) and not reader.canAny(["publish"])
