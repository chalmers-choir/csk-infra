"""Run a command against a new loopback Garage. Requires Garage 2.6.0 on PATH."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def run(root, command):
    clean = {'PATH': os.environ['PATH'], 'RUST_LOG': 'error'}
    if not subprocess.check_output(['garage', '--version'], env=clean).startswith(b'garage v2.6.0 '):
        sys.exit('Expected Garage 2.6.0')
    rpc, api = port(), port()
    config = root / 'garage.toml'
    config.write_text(f'''metadata_dir = "{root}/meta"
data_dir = "{root}/data"
db_engine = "lmdb"
replication_factor = 1
rpc_bind_addr = "127.0.0.1:{rpc}"
rpc_public_addr = "127.0.0.1:{rpc}"
rpc_secret = "{secrets.token_hex(32)}"
[s3_api]
s3_region = "garage"
api_bind_addr = "127.0.0.1:{api}"
''')
    cli = ['garage', '-c', str(config)]

    def call(*args):
        result = subprocess.run([*cli, *args], env=clean, capture_output=True, timeout=10)
        if result.returncode:
            raise RuntimeError('Garage fixture failed during ' + args[0])
        return result.stdout.decode()

    server = subprocess.Popen([*cli, 'server'], env=clean, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if server.poll() is not None:
                sys.exit('Garage exited during startup')
            try:
                node = call('node', 'id').split('@')[0].strip()
                call('status')
                break
            except RuntimeError:
                time.sleep(.2)
        else:
            sys.exit('Garage startup timed out')
        call('layout', 'assign', '-z', 'test', '-c', '1G', node)
        call('layout', 'apply', '--version', '1')
        env = {k: v for k, v in os.environ.items() if not k.startswith(('AWS_', 'S3_', 'GARAGE_'))}
        env.update(S3_ENDPOINT=f'http://127.0.0.1:{api}', S3_REGION='garage')
        for prefix in ('S3_', 'OTHER_S3_'):
            bucket = 'fixture-' + secrets.token_hex(8)
            key, secret = 'GK' + secrets.token_hex(12), secrets.token_hex(32)
            call('bucket', 'create', bucket)
            call('key', 'import', '--yes', '-n', bucket, key, secret)
            call('bucket', 'allow', '--read', '--write', '--key', key, bucket)
            env.update({prefix + 'BUCKET': bucket, prefix + 'ACCESS_KEY_ID': key,
                        prefix + 'SECRET_ACCESS_KEY': secret})
        return subprocess.call(command, env=env)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == '__main__':
    if not sys.argv[1:]:
        sys.exit('Supply a test command')
    with tempfile.TemporaryDirectory() as directory:
        sys.exit(run(Path(directory), sys.argv[1:]))
