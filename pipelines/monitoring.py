"""Read-only host/Docker telemetry and worker pulses; never execute farm jobs.

Run on the host: python -m pipelines.monitoring serve
Only loopback HTTP /metrics, /snapshot and /health are exposed. Docker CLI
access stays on the host: no socket, environment or command line enters API/UI.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.runtime/monitoring'
STALE_SECONDS = 90


def stamp():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path):
    try:
        path = Path(path)
        if path.stat().st_size > 1_000_000: return {}
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError): return {}


def age_seconds(value, now=None):
    try:
        point = datetime.fromisoformat(value.replace('Z', '+00:00'))
        age = ((now or datetime.now(timezone.utc)) - point).total_seconds()
        return age if age >= 0 else None
    except (ValueError, TypeError, AttributeError): return None


class WorkerPulse:
    def __init__(self, name, root=STATE):
        if not re.fullmatch(r'[a-z0-9-]{1,60}', name): raise ValueError('Invalid worker name')
        self.path = Path(root) / 'workers' / (name + '.json')
        self.stop = threading.Event(); self.phase = 'idle'; self.operation = None
        self.lock = threading.Lock()

    def update(self, phase, operation=None):
        with self.lock: self.phase, self.operation = phase, operation

    def write(self, status='RUNNING'):
        with self.lock:
            try:
                atomic_json(self.path, dict(heartbeat_at=stamp(), status=status,
                                           phase=self.phase, operation=self.operation))
            except OSError: pass  # A telemetry failure must not change job execution.

    def loop(self):
        while not self.stop.is_set():
            self.write(); self.stop.wait(10)


@contextmanager
def worker_pulse(name, root=STATE):
    pulse = WorkerPulse(name, root)
    thread = threading.Thread(target=pulse.loop, daemon=True); thread.start()
    try: yield pulse
    finally:
        pulse.stop.set(); thread.join(timeout=2); pulse.write('STOPPED')


def worker_snapshot(root=ROOT, now=None):
    root = Path(root)
    sources = {
        'admin-worker': root / '.runtime/monitoring/workers/admin-worker.json',
        'weather-scheduler': root / '.runtime/monitoring/workers/weather-scheduler.json',
        'weather-mlops': root / '.runtime/monitoring/workers/weather-mlops.json',
        'surface-era5-watcher': root / '.runtime/weather_ai_operations/era5_watcher.json',
        'surface-training': root / '.runtime/weather_surface_training/worker.json',
    }
    result = []
    for name, path in sources.items():
        raw = read_json(path); age = age_seconds(raw.get('heartbeat_at'), now)
        state = 'unobserved' if age is None else 'stopped' if raw.get('status') == 'STOPPED' else 'online' if age <= STALE_SECONDS else 'stale'
        result.append(dict(worker=name, state=state, heartbeat_at=raw.get('heartbeat_at'),
                           age_seconds=age, phase=raw.get('phase'), operation=raw.get('operation')))
    jobs = []
    for path in sorted((root / '.runtime/weather_surface_training/jobs').glob('*.json'), reverse=True)[:100]:
        row = read_json(path)
        if row.get('status') in {'QUEUED', 'RUNNING'}:
            jobs.append({key: row.get(key) for key in ('job_id', 'status', 'phase', 'created_at', 'started_at')})
    return result, jobs


def byte_value(value):
    match = re.fullmatch(r'\s*([\d.]+)\s*(B|[kKMGT]i?B)\s*', str(value))
    if not match: return None
    number, unit = float(match[1]), match[2]
    if not math.isfinite(number) or number < 0: return None
    power = 0 if unit == 'B' else 'KMGT'.index(unit[0].upper()) + 1
    return number * ((1024 if 'i' in unit else 1000) ** power)


def pair(value):
    pieces = str(value).split('/')
    return [byte_value(v) for v in pieces] if len(pieces) == 2 else [None, None]


def docker_command(args):
    completed = subprocess.run(['docker', *args], capture_output=True, text=True,
                               encoding='utf-8', timeout=20, check=True,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    return completed.stdout


def docker_snapshot(project='agro-weather', run=docker_command):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', project): raise ValueError('Invalid project')
    checked = stamp()
    try:
        ids = run(['ps', '-a', '--filter', f'label=com.docker.compose.project={project}', '--format', '{{.ID}}']).split()
        if not ids: return dict(status='connected', checked_at=checked, containers=[])
        # Deliberately whitelist fields in the CLI: never capture Config.Env,
        # command, mount paths, health-check logs or raw inspect documents.
        template = ('{"id":{{json .Id}},"name":{{json .Name}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},'
                    '"state":{{json .State.Status}},"health":{{with (index .State "Health")}}{{json .Status}}{{else}}"none"{{end}},'
                    '"started_at":{{json .State.StartedAt}},"exit_code":{{json .State.ExitCode}},"restarts":{{json .RestartCount}}}')
        rows = [json.loads(line) for line in run(['inspect', '--format', template, *ids]).splitlines() if line.strip()]
        rows = [row for row in rows if row.get('service')]
        running = [row['id'] for row in rows if row['state'] == 'running']
        stats = {row.get('ID'): row for row in (json.loads(line) for line in run(['stats', '--no-stream', '--format', '{{json .}}', *running]).splitlines() if line.strip())} if running else {}
        for row in rows:
            raw = next((v for key, v in stats.items() if row['id'].startswith(key)), {})
            row.pop('id', None); row['name'] = row['name'].lstrip('/')
            try: cpu = float(raw.get('CPUPerc', '').rstrip('%'))
            except (ValueError, TypeError): cpu = None
            row['cpu_percent'] = cpu if cpu is not None and math.isfinite(cpu) and cpu >= 0 else None
            row['memory_bytes'], row['memory_limit_bytes'] = pair(raw.get('MemUsage'))
            row['network_rx_bytes'], row['network_tx_bytes'] = pair(raw.get('NetIO'))
            row['block_read_bytes'], row['block_write_bytes'] = pair(raw.get('BlockIO'))
            try: row['pids'] = int(raw['PIDs'])
            except (KeyError, ValueError, TypeError): row['pids'] = None
        return dict(status='connected', checked_at=checked, containers=rows)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
        return dict(status='unavailable', checked_at=checked, error_type=type(error).__name__, containers=[])


def host_snapshot(psutil):
    checked = stamp(); mem = psutil.virtual_memory(); disk = psutil.disk_io_counters()
    volumes = []
    for part in psutil.disk_partitions(all=False):
        if os.name == 'nt' and ('cdrom' in part.opts or not part.fstype): continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
            volumes.append(dict(volume=part.device, total_bytes=usage.total, free_bytes=usage.free,
                                used_percent=usage.percent))
        except (OSError, PermissionError): continue
    interfaces = [dict(interface=name, rx_bytes=row.bytes_recv, tx_bytes=row.bytes_sent)
                  for name, row in psutil.net_io_counters(pernic=True).items()]
    return dict(status='available', checked_at=checked, platform=platform.system(), cpu_percent=psutil.cpu_percent(None),
                cpu_count=psutil.cpu_count(), memory_total_bytes=mem.total, memory_available_bytes=mem.available,
                memory_used_percent=100 * (1 - mem.available / mem.total), uptime_seconds=max(0, time.time() - psutil.boot_time()),
                disk_read_bytes=disk.read_bytes if disk else None, disk_write_bytes=disk.write_bytes if disk else None,
                volumes=volumes, interfaces=interfaces)


class SnapshotCollector:
    def __init__(self, read): self.read = read

    def collect(self):
        from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
        state = self.read(); host = state.get('host', {}); docker = state.get('docker', {})
        def metric(name, value, labels=None, counter=False):
            if value is None or not isinstance(value, (int, float)) or not math.isfinite(value): return
            labels = labels or {}
            family = (CounterMetricFamily if counter else GaugeMetricFamily)(name, name.replace('_', ' '), labels=list(labels))
            family.add_metric(list(labels.values()), value); yield family
        if state.get('checked_at'):
            yield from metric('agro_host_agent_heartbeat_timestamp_seconds', datetime.fromisoformat(state['checked_at']).timestamp())
        yield from metric('agro_host_docker_collection_ok', int(docker.get('status') == 'connected'))
        for field in ['cpu_percent', 'cpu_count', 'memory_total_bytes', 'memory_available_bytes', 'memory_used_percent', 'uptime_seconds']:
            yield from metric('agro_host_' + field, host.get(field))
        for direction in ['read', 'write']:
            yield from metric('agro_host_disk_' + direction + '_bytes', host.get('disk_' + direction + '_bytes'), counter=True)
        # Each labelled family must be emitted once, not one HELP/TYPE per row.
        families = {}
        def add(name, value, labels, counter=False):
            if value is None or not isinstance(value, (int, float)) or not math.isfinite(value): return
            family = families.setdefault(name, (CounterMetricFamily if counter else GaugeMetricFamily)(name, name.replace('_', ' '), labels=list(labels)))
            family.add_metric(list(labels.values()), value)
        for row in host.get('volumes', []):
            for field in ['free_bytes', 'total_bytes', 'used_percent']: add('agro_host_volume_' + field, row[field], {'volume': row['volume']})
        for row in host.get('interfaces', []):
            for direction in ['rx', 'tx']: add('agro_host_network_' + direction + '_bytes', row[direction + '_bytes'], {'interface': row['interface']}, True)
        for row in docker.get('containers', []):
            labels = {'service': row['service'], 'name': row['name']}
            add('agro_container_info', 1, {**labels, 'state': row['state'], 'health': row['health']})
            add('agro_container_running', int(row['state'] == 'running'), labels)
            for field in ['cpu_percent', 'memory_bytes', 'memory_limit_bytes', 'pids', 'restarts', 'exit_code']:
                add('agro_container_' + field, row.get(field), labels, field == 'restarts')
            for field in ['network_rx_bytes', 'network_tx_bytes', 'block_read_bytes', 'block_write_bytes']:
                add('agro_container_' + field, row.get(field), labels, True)
        for row in state.get('workers', []):
            labels = {'worker': row['worker']}
            add('agro_worker_observed', int(row['age_seconds'] is not None), labels)
            add('agro_worker_expected', int(row['state'] != 'stopped' and row['age_seconds'] is not None), labels)
            add('agro_worker_online', int(row['state'] == 'online'), labels)
            add('agro_worker_heartbeat_age_seconds', row['age_seconds'], labels)
        for family in families.values(): yield family


def serve(port=9810, project='agro-weather', interval=15):
    import psutil
    from prometheus_client import CollectorRegistry, generate_latest, CONTENT_TYPE_LATEST
    state = {}; lock = threading.Lock()
    def read():
        with lock: return state.copy()
    def loop():
        psutil.cpu_percent(None); time.sleep(1)  # First non-blocking CPU sample is not meaningful.
        while True:
            cycle_started = time.monotonic()
            try: host = host_snapshot(psutil)
            except (OSError, RuntimeError) as error: host = dict(status='unavailable', error_type=type(error).__name__)
            workers, training = worker_snapshot()
            value = dict(checked_at=stamp(), host=host, docker=docker_snapshot(project), workers=workers,
                         training_jobs=training, stale_after_seconds=STALE_SECONDS)
            value['checked_at'] = stamp()
            with lock: state.clear(); state.update(value)
            try: atomic_json(STATE / 'agent.json', dict(pid=os.getpid(), heartbeat_at=value['checked_at'], port=port))
            except OSError: pass
            time.sleep(max(1, interval - (time.monotonic() - cycle_started)))
    registry = CollectorRegistry(); registry.register(SnapshotCollector(read))
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in {'/metrics', '/snapshot', '/health'}:
                self.send_error(404); return
            current = read()
            if not current: self.send_error(503, 'Sampling'); return
            body = generate_latest(registry) if self.path == '/metrics' else json.dumps(current if self.path == '/snapshot' else {'status': 'ready'}).encode()
            self.send_response(200); self.send_header('Content-Type', CONTENT_TYPE_LATEST if self.path == '/metrics' else 'application/json')
            self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *_args): pass
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    threading.Thread(target=loop, daemon=True).start()
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['serve'])
    parser.add_argument('--port', type=int, default=9810)
    parser.add_argument('--project', default='agro-weather')
    args = parser.parse_args(); serve(args.port, args.project)


if __name__ == '__main__': main()
