"""Str, Arr, Carbon and localisation: the helpers every Laravel app leans on."""

import datetime as dt

from piravel import Arr, Carbon, Lang, Str, __, collect, data_fill, data_get, data_set, now, trans_choice
from piravel.foundation.application import Application


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_str_covers_laravel_helpers():
    assert Str.slug("Piravel Framework @ 2026") == "piravel-framework-at-2026"
    assert Str.camel("foo_bar baz") == "fooBarBaz" and Str.studly("foo_bar") == "FooBar" and Str.snake("fooBar") == "foo_bar"
    assert Str.kebab("fooBar") == "foo-bar" and Str.headline("steve_jobs") == "Steve Jobs" and Str.title("a tale of two cities") == "A Tale Of Two Cities"
    assert Str.limit("The quick brown fox", 9) == "The quick..." and Str.words("one two three four", 2, " >>>") == "one two >>>"
    assert Str.after("App\\Http\\Controllers", "App\\") == "Http\\Controllers" and Str.beforeLast("a.b.c", ".") == "a.b"
    assert Str.between("[tag]", "[", "]") == "tag" and Str.contains("Piravel", ["rav", "nope"]) and not Str.contains("Piravel", "x")
    assert Str.startsWith("Piravel", "Pir") and Str.endsWith("Piravel", ["el", "zz"]) and Str.is_("foo*", "foobar")
    assert Str.finish("path", "/") == "path/" and Str.finish("path/", "/") == "path/" and Str.start("path", "/") == "/path"
    assert Str.mask("taylor@example.com", "*", 3) == "tay***************" and Str.mask("taylor@example.com", "*", -15, 3) == "tay***@example.com"
    assert Str.plural("child") == "children" and Str.plural("car", 1) == "car" and Str.singular("cars") == "car"
    assert Str.replaceArray("?", ["8:30", "9:00"], "The event will take place between ? and ?") == "The event will take place between 8:30 and 9:00"
    assert Str.replaceFirst("a", "x", "banana") == "bxnana" and Str.replaceLast("a", "x", "banana") == "bananx"
    assert Str.squish("  hello    world ") == "hello world" and Str.reverse("abc") == "cba" and Str.wordCount("Hello, world!") == 2
    assert Str.padLeft("5", 3, "0") == "005" and Str.padBoth("x", 5, "-") == "--x--" and Str.swap({"Tacos": "Burritos", "great": "fantastic"}, "Tacos are great!") == "Burritos are fantastic!"
    assert Str.isUuid(Str.uuid()) and Str.isUlid(Str.ulid()) and len(Str.random(40)) == 40 and Str.isJson('{"a": 1}') and not Str.isJson("{")
    assert Str.ucfirst("piravel") == "Piravel" and Str.lcfirst("Piravel") == "piravel" and Str.wrap("value", '"') == '"value"'
    assert Str.match(r"bar(?:s)?", "foo bars") == "bars" and Str.matchAll(r"f(\w*)", "foo faa") == ["oo", "aa"]
    assert Str.toBase64("Piravel") == "UGlyYXZlbA==" and Str.excerpt("This is my name", "my", {"radius": 3}) == "...is my na..."

    fluent = Str.of("  Hello World  ").trim().lower().replace("world", "piravel").append("!").ucfirst()
    assert str(fluent) == "Hello piravel!" and fluent.startsWith("Hello") and fluent.length() == 14
    assert Str.of("a,b,c").explode(",") == ["a", "b", "c"] and Str.of("user@example.com").after("@").before(".").toString() == "example"
    assert Str.of("").whenEmpty(lambda text: text.append("empty")).exactly("empty") and Str.of("42").toInteger() == 42
    assert Str.of("/var/www/index.html").basename().toString() == "index.html" and Str.of("snake_case").studly() == "SnakeCase"

    Str.createRandomStringsUsingSequence(["first", "second"])
    try:
        assert Str.random() == "first" and Str.random() == "second"
    finally:
        Str.createRandomStringsNormally()
    frozen = Str.freezeUuids()
    try:
        assert Str.uuid() == frozen == Str.uuid()
    finally:
        Str.createUuidsNormally()


def test_arr_and_data_helpers():
    config = {"database": {"default": "sqlite", "connections": {"sqlite": {"driver": "sqlite"}, "mysql": {"driver": "mysql"}}}}
    assert Arr.get(config, "database.connections.mysql.driver") == "mysql" and Arr.get(config, "database.missing", "none") == "none"
    assert Arr.has(config, "database.default") and not Arr.has(config, ["database.default", "database.port"]) and Arr.hasAny(config, ["nope", "database"])
    assert Arr.dot({"products": {"desk": {"price": 100}}}) == {"products.desk.price": 100}
    assert Arr.undot({"user.name": "Ada", "user.role": "admin"}) == {"user": {"name": "Ada", "role": "admin"}}
    assert Arr.only({"name": "Desk", "price": 100, "orders": 10}, ["name", "price"]) == {"name": "Desk", "price": 100}
    assert Arr.except_({"name": "Desk", "price": 100}, ["price"]) == {"name": "Desk"}
    assert Arr.pluck([{"developer": {"id": 1, "name": "Taylor"}}, {"developer": {"id": 2, "name": "Abigail"}}], "developer.name") == ["Taylor", "Abigail"]
    assert Arr.pluck([{"developer": {"id": 1, "name": "Taylor"}}], "developer.name", "developer.id") == {1: "Taylor"}
    assert Arr.flatten({"name": "Joe", "languages": ["PHP", "Ruby"]}) == ["Joe", "PHP", "Ruby"] and Arr.collapse([[1, 2], [3]]) == [1, 2, 3]
    assert Arr.first([100, 200, 300], lambda value, key: value >= 150) == 200 and Arr.last([100, 200, 300], lambda value, key: value >= 150) == 300
    assert Arr.where([100, "200", 300, "400"], lambda value, key: isinstance(value, str)) == ["200", "400"]
    assert Arr.whereNotNull([0, None, 1]) == [0, 1] and Arr.wrap("x") == ["x"] and Arr.wrap(None) == [] and Arr.wrap(["y"]) == ["y"]
    assert Arr.join(["Tailwind", "Alpine", "Laravel"], ", ", " and ") == "Tailwind, Alpine and Laravel"
    assert Arr.keyBy([{"id": 7, "name": "a"}, {"id": 9, "name": "b"}], "id")[9]["name"] == "b"
    assert Arr.crossJoin([1, 2], ["a", "b"]) == [[1, "a"], [1, "b"], [2, "a"], [2, "b"]] and Arr.divide({"a": 1}) == (["a"], [1])
    assert Arr.prependKeysWith({"name": "Desk"}, "product.") == {"product.name": "Desk"} and Arr.query({"name": "Taylor", "order": {"column": "created_at"}}) == "name=Taylor&order.column=created_at"
    assert Arr.sort([3, 1, 2]) == [1, 2, 3] and Arr.sortDesc([3, 1, 2]) == [3, 2, 1] and Arr.sort([{"n": 2}, {"n": 1}], "n") == [{"n": 1}, {"n": 2}]
    assert Arr.sortRecursive({"b": [3, 1], "a": {"z": 1, "y": 2}}) == {"a": {"y": 2, "z": 1}, "b": [1, 3]}
    assert Arr.toCssClasses({"p-4": True, "font-bold": False, "bg-red": True}) == "p-4 bg-red"
    assert Arr.isAssoc({"a": 1}) and Arr.isList([1]) and Arr.exists({"a": 1}, "a") and Arr.accessible([]) and not Arr.accessible("s")
    assert Arr.take([1, 2, 3, 4], 2) == [1, 2] and Arr.take([1, 2, 3, 4], -2) == [3, 4] and Arr.random([1, 2, 3], 3) and Arr.string({"k": "v"}, "k") == "v"

    items = {"name": "Desk", "price": 100}
    Arr.set(items, "meta.color", "red")
    assert items["meta"] == {"color": "red"} and Arr.pull(items, "price") == 100 and "price" not in items
    Arr.forget(items, "meta.color")
    assert items["meta"] == {} and Arr.add(items, "price", 50)["price"] == 50

    order = {"products": [{"name": "Desk", "price": 100}, {"name": "Chair", "price": 50}], "shipping": {"city": "Lagos"}}
    assert data_get(order, "products.*.name") == ["Desk", "Chair"] and data_get(order, "shipping.city") == "Lagos" and data_get(order, "missing.key", "default") == "default"
    data_set(order, "products.*.price", 200)
    assert [product["price"] for product in order["products"]] == [200, 200]
    data_fill(order, "shipping.city", "Abuja")
    data_fill(order, "shipping.country", "Nigeria")
    assert order["shipping"] == {"city": "Lagos", "country": "Nigeria"}
    assert collect([1, 2, 3]).sum() == 6 if hasattr(collect([]), "sum") else collect([1, 2, 3]) == [1, 2, 3]


def test_carbon_dates():
    moment = Carbon.create(2026, 1, 31, 10, 5, 0)
    assert moment.addMonth().toDateString() == "2026-03-03" and moment.addMonthNoOverflow().toDateString() == "2026-02-28"
    assert moment.addDays(2).day == 2 and moment.subWeek().toDateString() == "2026-01-24" and moment.addYears(1).year == 2027
    assert moment.startOfDay().toTimeString() == "00:00:00" and moment.endOfMonth().toDateTimeString() == "2026-01-31 23:59:59"
    assert moment.startOfWeek().toDateString() == "2026-01-26" and moment.endOfWeek().toDateString() == "2026-02-01" and moment.isSaturday()
    assert moment.format("D, jS F Y g:ia") == "Sat, 31st January 2026 10:05am" and moment.format("Y-m-d\\TH:i:sP") == "2026-01-31T10:05:00+00:00"
    assert moment.isoFormat("dddd, MMMM Do YYYY [at] HH:mm") == "Saturday, January 31st 2026 at 10:05"
    assert moment.toIso8601String() == "2026-01-31T10:05:00+00:00" and moment.toRfc2822String() == "Sat, 31 Jan 2026 10:05:00 +0000"
    assert moment.diffInDays(Carbon.create(2026, 2, 10)) == 9 and moment.diffInHours("2026-01-31 13:05") == 3 and moment.diffInMonths("2026-04-30") == 2
    assert moment.diffForHumans(Carbon.create(2026, 2, 1)) == "13 hours before" and Carbon.create(2026, 2, 1).diffForHumans(moment) == "13 hours after"
    assert moment.quarter == 1 and moment.dayOfWeek == 6 and moment.daysInMonth == 31 and moment.weekOfYear == 5 and not moment.isLeapYear()
    assert moment.between("2026-01-01", "2026-12-31") and moment.gt("2025-12-31") and moment.lte(moment.copy()) and moment.isSameMonth("2026-01-01")
    assert Carbon.parse("2026-12-09T14:30:00Z").setTimezone("Africa/Lagos").format("H:i e") == "15:30 Africa/Lagos"
    assert Carbon.parse("09/12/2026").toDateString() == "2026-09-12" and Carbon.createFromFormat("d/m/Y H:i", "09/12/2026 14:30").format("Y-m-d H:i") == "2026-12-09 14:30"
    assert Carbon.createFromTimestamp(0).toDateTimeString() == "1970-01-01 00:00:00" and Carbon.make("not a date") is None
    assert isinstance(moment + dt.timedelta(days=1), Carbon) and (Carbon.create(2026, 2, 1) - moment).days == 0

    Carbon.setTestNow("2026-06-15 12:00:00")
    try:
        assert now().toDateTimeString() == "2026-06-15 12:00:00" and Carbon.today().isMonday() and Carbon.tomorrow().day == 16
        assert Carbon.parse("+2 days").toDateString() == "2026-06-17" and Carbon.parse("3 hours ago").hour == 9
        assert Carbon.create(2026, 6, 15, 9).diffForHumans() == "3 hours ago" and Carbon.create(2026, 6, 17, 12).diffForHumans() == "2 days from now"
        assert Carbon.create(2026, 6, 14).isYesterday() and Carbon.create(2000, 6, 15).age == 26 and Carbon.create(2026, 6, 15, 13).isFuture()
        assert Carbon.now().next(Carbon.FRIDAY if hasattr(Carbon, "FRIDAY") else 5).toDateString() == "2026-06-19"
    finally:
        Carbon.setTestNow()
    assert not Carbon.hasTestNow()


def test_translations_from_lang_files(project):
    write(project, "lang/en/messages.py", "translations = {'welcome': 'Welcome, :name!', 'apples': '{0} There are none|[1,19] There are some|[20,*] There are many', "
                                          "'minutes': ':count minute|:count minutes', 'nested': {'deep': 'Found it'}}\n")
    write(project, "lang/fr/messages.py", "translations = {'welcome': 'Bienvenue, :Name !'}\n")
    write(project, "lang/fr.json", '{"I love programming.": "J\'adore programmer."}\n')
    write(project, "resources/views/greeting.blade.html", "<p>{{ __('messages.welcome', {'name': name}) }}</p>")
    app = Application(project).boot()

    assert __("messages.welcome", {"name": "ada"}) == "Welcome, ada!" and __("messages.nested.deep") == "Found it"
    assert __("messages.missing") == "messages.missing" and __("I love programming.") == "I love programming."
    assert trans_choice("messages.apples", 0) == "There are none" and trans_choice("messages.apples", 5) == "There are some" and trans_choice("messages.apples", 50) == "There are many"
    assert trans_choice("messages.minutes", 1) == "1 minute" and trans_choice("messages.minutes", 7) == "7 minutes"
    assert Lang.has("messages.welcome") and not Lang.has("messages.nope") and Lang.getLocale() == "en"

    app.setLocale("fr")
    assert app.getLocale() == "fr" and __("messages.welcome", {"name": "ada"}) == "Bienvenue, Ada !"
    assert __("I love programming.") == "J'adore programmer." and __("messages.nested.deep") == "Found it"  # falls back to en
    assert __("messages.welcome", {"name": "Ada"}, "en") == "Welcome, Ada!"

    from piravel import view

    assert "Bienvenue, Ada !" in view("greeting", {"name": "Ada"}).render()
    Lang.handleMissingKeysUsing(lambda key, locale, fallback: f"[{key}]")
    try:
        assert __("messages.nope") == "[messages.nope]"
    finally:
        Lang.handleMissingKeysUsing(None)
