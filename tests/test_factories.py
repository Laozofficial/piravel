"""Model factories: definitions, states, sequences, relationships, hooks, fake() and make:factory."""

from snakeorm import Factory, Sequence, fake
from piravel.foundation.application import Application


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def useProject(project, console):
    write(project, "config/database.py", "config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}\n")
    write(project, "database/__init__.py", "")
    write(project, "database/factories/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    write(project, "app/Models/User.py", """
from snakeorm import HasFactory, Model
from snakeorm import HasMany

class User(HasFactory, Model):
    table = 'users'
    fillable = ['name', 'email', 'role', 'email_verified_at']
    posts = HasMany('Post')
""")
    write(project, "app/Models/Post.py", """
from snakeorm import HasFactory, Model
from snakeorm import BelongsTo

class Post(HasFactory, Model):
    table = 'posts'
    fillable = ['title', 'user_id']
    author = BelongsTo('User', foreignKey='user_id')
""")
    write(project, "database/factories/UserFactory.py", """
from snakeorm import Factory, fake

class UserFactory(Factory):
    def definition(this):
        return {'name': fake().name(), 'email': fake().unique().safeEmail(), 'role': 'member', 'email_verified_at': '2026-01-01 00:00:00'}

    def unverified(this):
        return this.state(lambda attributes: {'email_verified_at': None})

    def admin(this):
        return this.state({'role': 'admin'})
""")
    write(project, "database/factories/PostFactory.py", """
from snakeorm import Factory, fake
from app.Models.User import User

class PostFactory(Factory):
    def definition(this):
        return {'title': fake().sentence(3), 'user_id': User.factory()}
""")
    write(project, "database/migrations/2026_01_01_000000_create_tables.py", """
from snakeorm import Migration, Schema

class CreateTables(Migration):
    def up(this):
        with Schema.create('users') as table:
            table.id()
            table.string('name')
            table.string('email').unique()
            table.string('role').default('member')
            table.timestamp('email_verified_at').nullable()
            table.timestamps()
        with Schema.create('posts') as table:
            table.id()
            table.string('title')
            table.foreignId('user_id')
            table.timestamps()

    def down(this):
        Schema.dropIfExists('posts')
        Schema.dropIfExists('users')
""")
    code, out, err = run(console, "migrate")
    assert code == 0, out + err
    Application(project).boot()


def test_factories_make_create_states_and_sequences(project, console):
    useProject(project, console)
    from app.Models.Post import Post
    from app.Models.User import User

    user = User.factory().make()
    assert not user.exists and user.name and "@" in user.email and user.role == "member"

    admins = User.factory().count(3).admin().create()
    assert len(admins) == 3 and all(admin.exists and admin.role == "admin" for admin in admins)
    assert User.query().count() == 3 and len({admin.email for admin in admins}) == 3

    unverified = User.factory().unverified().create({"name": "Ada"})
    assert unverified.name == "Ada" and unverified.email_verified_at is None

    staff = User.factory().count(4).sequence({"role": "editor"}, {"role": "viewer"}).create()
    assert [member.role for member in staff] == ["editor", "viewer", "editor", "viewer"]
    numbered = User.factory().count(2).sequence(lambda sequence: {"name": f"User {sequence.index}"}).make()
    assert [member.name for member in numbered] == ["User 0", "User 1"]

    raw = User.factory().raw({"role": "ghost"})
    assert isinstance(raw, dict) and raw["role"] == "ghost"
    assert User.factory(2).make().__class__.__name__ == "Collection" or len(User.factory(2).make()) == 2
    assert User.factory({"role": "owner"}).make().role == "owner"

    post = Post.factory().create()
    assert post.user_id and User.find(post.user_id) is not None

    author = User.factory().create()
    posts = Post.factory().count(2).for_(author, "author").create()
    assert all(item.user_id == author.id for item in posts)
    assert Post.factory().forAuthor(author).make().user_id == author.id

    prolific = User.factory().has(Post.factory().count(3), "posts").create()
    assert Post.query().where("user_id", prolific.id).count() == 3
    assert Post.query().where("user_id", User.factory().hasPosts(2).create().id).count() == 2

    seen = []
    hooked = User.factory().afterMaking(lambda model: seen.append(("made", model.exists))).afterCreating(lambda model: seen.append(("created", model.exists))).create()
    assert hooked.exists and seen == [("made", False), ("created", True)]

    class InlineFactory(Factory):
        model = User

        def definition(this):
            return {"name": "Inline", "email": fake().unique().safeEmail()}

    assert InlineFactory.new().create().name == "Inline" and InlineFactory.times(2).make()[1].name == "Inline"
    assert Sequence("a", "b")() == "a"


def test_fake_and_make_factory(project, console):
    generator = fake()
    assert generator.firstName() and generator.first_name() and 1 <= generator.numberBetween(1, 5) <= 5
    assert generator.randomElement(["x"]) == "x" and isinstance(generator.boolean(), bool) and generator.date("Y").isdigit()
    assert len({generator.unique().numberBetween(1, 10) for _ in range(10)}) == 10
    assert generator.optional(0, "none").name() == "none"
    assert generator.dateTimeBetween("-1 year", "now").year >= 2025

    code, out, err = run(console, "make:factory", "ProductFactory")
    assert code == 0, out + err
    content = (project / "database" / "factories" / "ProductFactory.py").read_text(encoding="utf-8")
    assert "class ProductFactory(Factory):" in content and "Product.factory()" in content

    code, out, err = run(console, "make:model", "Order", "--factory")
    assert code == 0, out + err
    assert (project / "database" / "factories" / "OrderFactory.py").is_file()
    assert "HasFactory" in (project / "app" / "Models" / "Order.py").read_text(encoding="utf-8")


def test_factories_write_columns_outside_fillable(project, console):
    """As in Laravel, a factory is not a form: it sets every column it defines, fillable or not."""
    useProject(project, console)
    from app.Models.User import User

    class BackdatedFactory(Factory):
        model = User

        def definition(this):
            return {"name": "Old", "email": fake().unique().safeEmail(), "created_at": "2020-01-02 03:04:05"}

    user = BackdatedFactory.new().create()
    assert str(User.find(user.id).created_at).startswith("2020-01-02")
    # A form going through fill() still cannot set it
    assert "created_at" not in User({"created_at": "2020-01-02 03:04:05"}).attributes


def test_relationships_come_from_snakeorm_and_piravel_says_so():
    import pytest

    import piravel
    import snakeorm

    for name in ["HasOne", "HasMany", "BelongsTo", "BelongsToMany", "HasOneThrough", "HasManyThrough", "MorphOne",
                 "MorphMany", "MorphTo", "MorphToMany", "MorphedByMany", "Relation", "Model", "Factory", "Seeder"]:
        assert name in snakeorm.__all__ and name not in piravel.__all__
        with pytest.raises(ImportError, match=f"from snakeorm import {name}"):
            getattr(piravel, name)
    from snakeorm.schema import morphs, nullableMorphs  # noqa: F401

    assert piravel.class_basename(snakeorm.Model) == "Model" and piravel.class_basename(snakeorm.Model()) == "Model"
