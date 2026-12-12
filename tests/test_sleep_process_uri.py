"""Sleep, Benchmark, Fluent, Uri, Process and Concurrency."""

import enum
import operator
import sys
import time
from functools import partial

import pytest

from venom import (
    Benchmark,
    Concurrency,
    Fluent,
    Process,
    ProcessFailedException,
    ProcessTimedOutException,
    Sleep,
    Uri,
)

PYTHON = sys.executable


@pytest.fixture(autouse=True)
def cleanFakes():
    yield
    Sleep.fake(False)
    Process.flushFakes()
    Concurrency.flush()


# Sleep ---------------------------------------------------------------------------------------------

def test_sleep_waits_for_the_time_given():
    started = time.perf_counter()
    Sleep.for_(40).milliseconds()
    Sleep.for_(0.02).seconds().and_(20).milliseconds()
    Sleep.usleep(20000)
    assert 0.09 <= time.perf_counter() - started < 1


def test_a_faked_sleep_records_and_does_not_wait():
    Sleep.fake()
    started = time.perf_counter()
    Sleep.for_(1).second().and_(500).milliseconds()
    Sleep.sleep(2)
    Sleep.for_(3).minutes()
    Sleep.for_(9).when(False).seconds()
    Sleep.for_(4).unless(False).seconds()
    assert time.perf_counter() - started < 0.5
    assert Sleep.recorded() == [1.5, 2.0, 180.0, 4.0]
    Sleep.assertSleptTimes(4)
    Sleep.assertSlept(lambda seconds: seconds == 2.0)
    Sleep.assertSequence([Sleep.for_(1.5).seconds(), Sleep.for_(2).seconds(), Sleep.for_(3).minutes(), 4])
    Sleep.assertSleptTimes(4)
    with pytest.raises(AssertionError):
        Sleep.assertNeverSlept()


def test_sleep_fake_callbacks_and_until():
    Sleep.fake()
    Sleep.assertNeverSlept()
    Sleep.assertInsomniac()
    moved = []
    Sleep.whenFakingSleep(moved.append)
    Sleep.for_(2).seconds()
    Sleep.until(time.time() + 30)
    assert moved[0] == 2.0 and 29 < moved[1] <= 30


# Benchmark -----------------------------------------------------------------------------------------

def test_benchmark_measures_one_many_and_named():
    assert Benchmark.measure(lambda: time.sleep(0.02)) >= 15
    assert len(Benchmark.measure([lambda: None, lambda: None], iterations=3)) == 2
    named = Benchmark.measure({'quick': lambda: None, 'slow': lambda: time.sleep(0.01)})
    assert set(named) == {'quick', 'slow'} and named['slow'] > named['quick']
    value, milliseconds = Benchmark.value(lambda: 'done')
    assert value == 'done' and milliseconds >= 0


def test_benchmark_dd_prints_and_stops(capsys):
    with pytest.raises(SystemExit):
        Benchmark.dd({'quick': lambda: None})
    assert 'quick:' in capsys.readouterr().out


# Fluent --------------------------------------------------------------------------------------------

class Status(enum.Enum):
    ACTIVE = 'active'


def test_fluent_reads_paths_and_types():
    settings = Fluent({'user': {'name': 'Ada', 'age': '36'}, 'active': 'yes', 'tags': ['a', 'b'],
                       'price': '9.5', 'status': 'active', 'joined': '2026-01-15', 'empty': ''})
    assert settings.get('user.name') == 'Ada' and settings.get('user.nope', 'x') == 'x'
    assert settings.get('missing', lambda: 'made') == 'made'
    assert settings.user == {'name': 'Ada', 'age': '36'} and settings['active'] == 'yes'
    assert settings.integer('user.age') == 36 and settings.float('price') == 9.5
    assert settings.boolean('active') is True and settings.boolean('empty') is False
    assert settings.string('user.age') == '36' and settings.array('tags') == ['a', 'b']
    assert settings.collect('tags').count() == 2
    assert settings.enum('status', Status) is Status.ACTIVE and settings.enum('user.name', Status) is None
    assert settings.date('joined').year == 2026 and settings.date('empty') is None
    assert settings.has('user.name', 'active') and settings.hasAny('nope', 'active') and settings.missing('nope')
    assert settings.filled('active') and settings.isNotFilled('empty')
    assert settings.scope('user').get('name') == 'Ada'


def test_fluent_writes_and_serializes():
    settings = Fluent({'a': 1})
    settings.set('nested.value', 2).fill({'b': 3})
    settings.c = 4
    settings['d'] = 5
    assert settings.toArray() == {'a': 1, 'nested': {'value': 2}, 'b': 3, 'c': 4, 'd': 5}
    assert settings.only('a', 'b') == {'a': 1, 'b': 3} and 'a' not in settings.except_('a')
    assert settings.all('a', 'nested.value') == {'a': 1, 'nested.value': 2}
    settings.forget('a', 'b')
    del settings.c
    assert 'a' not in settings and len(settings) == 2 and settings.isNotEmpty()
    assert settings.toJson() == '{"nested": {"value": 2}, "d": 5}'
    assert Fluent().isEmpty() and settings == {'nested': {'value': 2}, 'd': 5}


# Uri -----------------------------------------------------------------------------------------------

def test_uri_reads_every_part():
    uri = Uri.of('https://ada:secret@example.com:8443/posts/5?page=2&tags[]=a&tags[]=b#top')
    assert (uri.scheme(), uri.host(), uri.port(), uri.path(), uri.fragment()) == ('https', 'example.com', 8443, 'posts/5', 'top')
    assert uri.user() == 'ada' and uri.user(True) == 'ada:secret' and uri.password() == 'secret'
    assert uri.query().all() == {'page': '2', 'tags': ['a', 'b']}
    assert uri.query().get('page') == '2' and uri.query().has('page') and uri.query().missing('sort')
    assert list(uri.pathSegments()) == ['posts', '5']
    assert Uri.of('https://example.com').path() == '/' and Uri.of('').isEmpty()
    assert str(uri) == 'https://ada:secret@example.com:8443/posts/5?page=2&tags[]=a&tags[]=b#top'


def test_uri_builds_changed_copies():
    base = Uri.of('https://example.com/a?x=1&y=2')
    changed = base.withScheme('http').withHost('venom.test').withPort(8000).withPath('users').withFragment('#list')
    assert changed.value() == 'http://venom.test:8000/users?x=1&y=2#list'
    assert base.value() == 'https://example.com/a?x=1&y=2'
    assert base.withQuery({'y': 3, 'z': True}).query().all() == {'x': '1', 'y': '3', 'z': '1'}
    assert base.withQuery({'x': None}).value() == 'https://example.com/a?y=2'
    assert base.withQueryIfMissing({'x': 9, 'new': 1}).query().all() == {'x': '1', 'y': '2', 'new': '1'}
    assert base.replaceQuery({'only': 1}).value() == 'https://example.com/a?only=1'
    assert base.withoutQuery('x').value() == 'https://example.com/a?y=2'
    assert base.withoutQuery(['x', 'y']).value() == base.withoutQuery().value() == 'https://example.com/a'
    assert base.pushOntoQuery('tags', ['a', 'b']).query().get('tags') == ['a', 'b']
    assert base.withUser('ada', 'pw').value() == 'https://ada:pw@example.com/a?x=1&y=2'
    assert base == 'https://example.com/a?x=1&y=2' and base == Uri.of(base)


# Process -------------------------------------------------------------------------------------------

def test_process_runs_a_program_and_reads_it():
    result = Process.run([PYTHON, '-c', 'print("hello")'])
    assert result.successful() and result.output().strip() == 'hello' and result.exitCode() == 0
    assert result.seeInOutput('hell') and result.throw() is result

    failed = Process.run([PYTHON, '-c', 'import sys; sys.stderr.write("broken"); sys.exit(3)'])
    assert failed.failed() and failed.exitCode() == 3 and failed.seeInErrorOutput('broken')
    with pytest.raises(ProcessFailedException) as caught:
        failed.throw()
    assert 'exit code 3' in str(caught.value) and caught.value.result is failed
    assert failed.throwIf(False) is failed


def test_process_options(tmp_path):
    script = 'import os, sys; print(os.getcwd()); print(os.environ.get("VENOM_PROBE")); print(sys.stdin.read().upper())'
    result = Process.path(tmp_path).env({'VENOM_PROBE': 'set'}).input('typed').run([PYTHON, '-c', script])
    lines = result.output().split()
    assert lines[0].lower().endswith(tmp_path.name.lower()) and lines[1:] == ['set', 'TYPED']
    assert Process.quietly().run([PYTHON, '-c', 'print("unseen")']).output() == ''
    seen = []
    Process.run([PYTHON, '-c', 'print("line")'], lambda kind, line: seen.append((kind, line.strip())))
    assert seen == [('out', 'line')]
    assert Process.run('echo shell').output().strip() == 'shell'


def test_process_timeout_start_pool_and_pipe():
    with pytest.raises(ProcessTimedOutException):
        Process.timeout(0.3).run([PYTHON, '-c', 'import time; time.sleep(5)'])

    running = Process.start([PYTHON, '-c', 'import time; print("up", flush=True); time.sleep(0.2)'])
    assert running.id() > 0
    result = running.wait()
    assert not running.running() and result.output().strip() == 'up'

    stopped = Process.forever().start([PYTHON, '-c', 'import time; time.sleep(30)'])
    assert stopped.running()
    stopped.kill()
    assert stopped.wait().failed()

    results = Process.concurrently(lambda pool: [
        pool.command([PYTHON, '-c', 'print(1)']),
        pool.as_('second').command([PYTHON, '-c', 'print(2)']),
    ])
    assert results[0].output().strip() == '1' and results['second'].output().strip() == '2'
    assert results.successful() and len(results) == 2

    piped = Process.pipe([[PYTHON, '-c', 'print("zebra")'],
                          [PYTHON, '-c', 'import sys; print(sys.stdin.read().strip().upper())']])
    assert piped.output().strip() == 'ZEBRA'


def test_process_fake_runs_nothing_and_asserts():
    Process.fake({
        'git *': Process.result('on branch main'),
        'deploy *': Process.result(errorOutput='denied', exitCode=1),
        'count': lambda pending: Process.result(['one', 'two']),
    })
    assert Process.run('git status').output() == 'on branch main'
    assert Process.run('deploy now').failed()
    assert Process.path('/tmp').run('count').output() == 'one\ntwo\n'
    assert Process.start('git log').wait().successful()
    Process.assertRan('git status')
    Process.assertRan(lambda pending: pending._path == '/tmp')
    Process.assertRanTimes('git *', 2)
    Process.assertDidntRun('rm *')
    with pytest.raises(AssertionError):
        Process.assertNothingRan()

    Process.preventStrayProcesses()
    with pytest.raises(RuntimeError, match='without a matching fake'):
        Process.run('unknown command')


def test_process_fake_with_no_arguments_fakes_everything():
    Process.fake()
    assert Process.run('anything at all').successful()
    Process.assertRan('anything at all')


# Concurrency ---------------------------------------------------------------------------------------

def double(number=21):
    return number * 2


def test_concurrency_runs_tasks_together_and_keeps_order():
    started = time.perf_counter()
    results = Concurrency.run([lambda: (time.sleep(0.2), 'slow')[1], lambda: 'quick', double])
    assert results == ['slow', 'quick', 42]
    assert Concurrency.run({'a': lambda: 1, 'b': lambda: 2}) == {'a': 1, 'b': 2}
    assert Concurrency.run(lambda: 'alone') == ['alone'] and Concurrency.run([]) == []
    together = Concurrency.run([lambda: time.sleep(0.2), lambda: time.sleep(0.2), lambda: time.sleep(0.2)])
    assert together == [None, None, None] and time.perf_counter() - started < 1.5


def test_concurrency_drivers_and_errors():
    assert Concurrency.driver('sync').run([lambda: 1, lambda: 2]) == [1, 2]
    # A function from the standard library: another test may reload this module, and the
    # process driver can only send a function that its module still owns.
    assert Concurrency.driver('process').run([partial(operator.mul, 21, 2), partial(operator.mul, 21, 2)]) == [42, 42]
    with pytest.raises(TypeError, match='top of a module'):
        Concurrency.driver('process').run([lambda: 1])
    with pytest.raises(ValueError, match='Unsupported concurrency driver'):
        Concurrency.driver('carrier-pigeon')
    with pytest.raises(ZeroDivisionError):
        Concurrency.run([lambda: 1 / 0])
    Concurrency.fake()
    assert Concurrency.driver().name == 'sync'


def test_concurrency_defer_runs_in_the_background():
    done = []
    deferred = Concurrency.defer([lambda: done.append('a'), lambda: done.append('b')])
    deferred.join(5)
    assert sorted(done) == ['a', 'b'] and deferred.done() and not deferred.errors
    failing = Concurrency.defer(lambda: 1 / 0).join(5)
    assert isinstance(failing.errors[0], ZeroDivisionError)
