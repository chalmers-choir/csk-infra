"""Exercise the provisioned LogQL rules using the pinned Loki and synthetic streams only."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / 'infrastructure/observability/compose.yml').read_text()
APPS = ('csk-hub', 'csk-bookie', 'klokkylen', 'utantill', 'chalmers-sangkor')
DIRECT = APPS[:-1]
PINNED_LOKI = re.search(r'^    image: (grafana/loki:\S+)$', COMPOSE, re.MULTILINE).group(1)
MINUTE = 60 * 1_000_000_000


def expression(uid):
    """The exact first expr in this rule, folded by YAML's >- as in provisioning."""
    rule = COMPOSE.split(f'- uid: {uid}\n', 1)[1]
    match = re.search(r'^                    expr: >-\n((?:^ {22}[^\n]+\n)+)', rule, re.MULTILINE)
    if not match:
        raise AssertionError(f'No LogQL expression in {uid}')
    return ' '.join(line.strip() for line in match.group(1).splitlines())


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class LokiAlerts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix='csk-alert-test-')
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        local = os.environ.get('LOKI_BINARY')
        storage = str(root / 'data') if local else '/tmp/loki'
        config = root / 'loki.yaml'
        port = free_port() if local else 3100
        config.write_text(f'''auth_enabled: true
server:
  http_listen_port: {port}
  grpc_listen_port: 0
  log_level: error
common:
  instance_addr: 127.0.0.1
  path_prefix: {storage}
  storage:
    filesystem:
      chunks_directory: {storage}/chunks
      rules_directory: {storage}/rules
  replication_factor: 1
  ring:
    kvstore:
      store: inmemory
schema_config:
  configs:
    - from: 2020-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index:
        prefix: index_
        period: 24h
''')
        config.chmod(0o644)
        if local:
            log = (root / 'loki.log').open('w+')
            cls.addClassCleanup(log.close)
            process = subprocess.Popen([local, '-config.file=' + str(config)], stdout=log, stderr=log)

            def stop():
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

            cls.addClassCleanup(stop)
            cls.diagnostic = lambda: (root / 'loki.log').read_text()[-8000:]
        else:
            container = subprocess.check_output([
                'docker', 'run', '--rm', '--detach', '--publish', '127.0.0.1::3100',
                '--volume', f'{config}:/etc/loki/test.yaml:ro', PINNED_LOKI,
                '-config.file=/etc/loki/test.yaml',
            ], text=True).strip()
            cls.addClassCleanup(subprocess.run, ['docker', 'rm', '-f', container],
                                capture_output=True, check=False)
            port = int(subprocess.check_output(['docker', 'port', container, '3100/tcp'], text=True).rsplit(':', 1)[-1])
            cls.diagnostic = lambda: subprocess.run(['docker', 'logs', container],
                                                     capture_output=True, text=True).stderr[-8000:]
        cls.url = f'http://127.0.0.1:{port}'
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                with urlopen(cls.url + '/ready', timeout=2) as response:
                    if response.status == 200:
                        return
            except (OSError, URLError):
                time.sleep(1)
        raise RuntimeError('Disposable Loki did not get ready:\n' + cls.diagnostic())

    def setUp(self):
        self.tenant = self._testMethodName
        self.now = time.time_ns()
        self.streams = defaultdict(list)

    def stamp(self, minutes=1):
        return datetime.fromtimestamp((self.now - minutes * MINUTE) / 1e9, timezone.utc).isoformat(
            timespec='milliseconds').replace('+00:00', 'Z')

    def event(self, stack, payload, minutes=1, environment='production'):
        labels = (stack, environment, 'app', 'info')
        self.streams[labels].append([str(int(self.now - minutes * MINUTE)), json.dumps(payload, separators=(',', ':'))])

    def legacy(self, app, feature='database', state='ok', minutes=1, reason=None):
        value = {'msg': 'feature.checked', 'feature': feature, 'state': state}
        if reason:
            value['reason'] = reason
        self.event(app, value, minutes)

    def round(self, app, features, *, state='fresh', version='1.2.0', minutes=1, count=None,
              emit_source=True, emit_stack='csk-ops', emit_environment='production', target_environment='production',
              row_version=None, row_round=None, observation_minutes=None):
        collected = self.stamp(minutes)
        # Use non-overlapping timestamps for the feature rows, ending with their source event.
        for i, (feature, feature_state) in enumerate(features):
            self.event(emit_stack, {
                'msg': 'ops.feature-polled', 'targetApp': app, 'targetEnvironment': target_environment,
                'targetVersion': row_version or version, 'feature': feature, 'state': feature_state,
                'checkedAt': self.stamp(observation_minutes if observation_minutes is not None else minutes),
                'collectedAt': row_round or collected,
            }, minutes + (len(features) - i) / 60000, emit_environment)
        if emit_source:
            source = {
                'msg': 'ops.feature-source', 'targetApp': app, 'targetEnvironment': target_environment,
                'targetVersion': version, 'state': state, 'checkedAt': collected,
            }
            if count is not None or state == 'fresh':
                source['featureCount'] = count if count is not None else len(features)
            self.event(emit_stack, source, minutes, emit_environment)

    def request(self, path, body=None):
        headers = {'X-Scope-OrgID': self.tenant}
        if body is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(body).encode()
        try:
            with urlopen(Request(self.url + path, data=body, headers=headers), timeout=20) as response:
                return response.read()
        except HTTPError as err:
            self.fail(f'Loki returned {err.code}: {err.read().decode()}')

    def evaluate(self):
        self.request('/loki/api/v1/push', {'streams': [
            {'stream': dict(zip(('stack', 'environment', 'container', 'level'), labels)),
             'values': sorted(values, key=lambda row: int(row[0]))}
            for labels, values in self.streams.items()
        ]})

        def query(uid):
            raw = self.request('/loki/api/v1/query?' + urlencode({'query': expression(uid), 'time': self.now}))
            return json.loads(raw)['data']['result']

        checks = query('csk-feature-fails')
        reports = query('csk-no-reports')
        self.assertEqual(len(checks), len({(r['metric']['stack'], r['metric']['feature']) for r in checks}))
        self.assertEqual(len(reports), len(APPS))
        self.assertEqual({r['metric']['stack'] for r in reports}, set(APPS))
        return (
            {(r['metric']['stack'], r['metric']['feature']): float(r['value'][1]) for r in checks},
            {r['metric']['stack']: float(r['value'][1]) for r in reports},
        )

    def test_legacy_fallback_and_collector_absence(self):
        for app in APPS:
            self.legacy(app, state='failed' if app == 'csk-hub' else 'ok')
        checks, reports = self.evaluate()
        self.assertEqual(checks[('csk-hub', 'database')], 1)
        self.assertEqual(reports, {app: int(app == 'chalmers-sangkor') for app in APPS})

    def test_overlap_uses_one_failure_per_app_feature_and_direct_replaces_silence(self):
        self.legacy('csk-hub', state='failed')
        self.legacy('csk-hub', 'storage', 'failed')
        self.legacy('csk-bookie', state='ok')
        self.round('csk-hub', [('database', 'ok'), ('storage', 'failed')])
        self.round('csk-bookie', [('database', 'failed')])
        self.round('klokkylen', [('database', 'ok')])
        self.round('utantill', [('database', 'ok')])
        self.legacy('chalmers-sangkor')
        checks, reports = self.evaluate()
        self.assertEqual(checks[('csk-hub', 'database')], 1)
        self.assertEqual(checks[('csk-hub', 'storage')], 1)
        self.assertEqual(checks[('csk-bookie', 'database')], 1)
        self.assertEqual(checks[('klokkylen', 'database')], 0)
        self.assertTrue(all(reports[app] > 0 for app in APPS))

    def test_latest_source_overrides_previous_fresh_round_or_missing_source(self):
        self.round('csk-hub', [('database', 'ok')], minutes=6)
        self.round('csk-hub', [], state='unconfigured', version=None)
        self.legacy('csk-hub', state='failed')
        self.round('csk-bookie', [('database', 'failed')], minutes=6)
        self.round('csk-bookie', [], state='version_mismatch', version='3.0.0')
        self.round('klokkylen', [('database', 'ok')], minutes=12)
        self.round('utantill', [('database', 'ok')], emit_source=False)
        checks, reports = self.evaluate()
        self.assertEqual(checks, {('csk-hub', 'database'): 1})
        self.assertTrue(all(reports[app] == 0 for app in DIRECT))

    def test_latest_fresh_round_replaces_older_direct_failure(self):
        self.round('csk-hub', [('database', 'failed')], minutes=6)
        self.round('csk-hub', [('database', 'ok')], version='1.3.0')
        self.round('csk-bookie', [], state='unavailable')
        checks, reports = self.evaluate()
        self.assertEqual(checks, {('csk-hub', 'database'): 0})
        self.assertEqual(reports['csk-hub'], 1)
        self.assertEqual(reports['csk-bookie'], 0)

    def test_partial_or_mismatched_round_does_not_satisfy_reports(self):
        self.round('csk-hub', [('database', 'ok')], count=2)
        self.round('csk-bookie', [('database', 'ok')], row_version='1.0.0')
        self.round('klokkylen', [('database', 'ok')], row_round=self.stamp(2))
        self.round('utantill', [('database', 'ok')], state='stale')
        checks, reports = self.evaluate()
        self.assertEqual(checks, {('csk-hub', 'database'): 0})
        self.assertTrue(all(reports[app] == 0 for app in DIRECT))

    def test_only_production_ops_for_production_targets_is_trusted(self):
        self.round('csk-hub', [('database', 'failed')], emit_stack='csk-ops-staging')
        self.round('csk-bookie', [('database', 'failed')], emit_environment='staging')
        self.round('klokkylen', [('database', 'failed')], target_environment='staging')
        self.round('utantill', [('database', 'failed')], target_environment='development')
        self.round('chalmers-sangkor', [('database', 'ok')])
        checks, reports = self.evaluate()
        self.assertEqual(checks, {})
        self.assertTrue(all(reports[app] == 0 for app in APPS))

    def test_domain_exceptions_are_narrow_and_original_email_observation_is_preserved(self):
        self.legacy('chalmers-sangkor', 'public-address', 'failed', reason='http_404')
        self.legacy('chalmers-sangkor', 'storage', 'failed', reason='http_404')
        self.legacy('csk-bookie', 'website', 'failed', reason='http_403')
        self.round('csk-bookie', [('website', 'waiting'), ('email', 'ok')], observation_minutes=20)
        self.round('csk-hub', [('database', 'waiting')])
        checks, reports = self.evaluate()
        self.assertEqual(checks[('chalmers-sangkor', 'public-address')], 0)
        self.assertEqual(checks[('chalmers-sangkor', 'storage')], 1)
        self.assertEqual(checks[('csk-bookie', 'website')], 0)
        self.assertEqual(checks[('csk-bookie', 'email')], 0)
        self.assertEqual(checks[('csk-hub', 'database')], 1)
        self.assertEqual(reports['csk-bookie'], 2)
        self.assertEqual(reports['chalmers-sangkor'], 2)


if __name__ == '__main__':
    unittest.main()
