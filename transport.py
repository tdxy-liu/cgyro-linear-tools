"""Local/SSH transport. Binary results go to disk, never capture_output."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MAX_REPLY = 16 * 1024**2


def command(config):
    if config['mode'] == 'local':
        return [sys.executable, '-B', '-']
    if config['mode'] != 'ssh':
        raise ValueError('Unsupported transport: ' + config['mode'])
    host = config['ssh_host']
    if not re.fullmatch(r'[A-Za-z0-9_.@-]+', host) or host.startswith('-'):
        raise ValueError('SSH 主机名无效')
    return ['ssh', '-p', str(int(config['ssh_port'])), '-o', 'BatchMode=yes',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=15', host, 'python3 -B -']


def execute(config, task, timeout=600, output_path=None, command_args=None):
    path = Path(output_path) if output_path is not None else None
    sink = path.open('wb') if path else tempfile.TemporaryFile()
    try:
        with sink, tempfile.TemporaryFile() as errors:
            result = subprocess.run(command_args if command_args is not None else command(config), input=task.encode('utf-8'),
                                    stdout=sink, stderr=errors, timeout=timeout)
            if result.returncode:
                errors.seek(max(0, errors.tell() - 65536))
                message = errors.read().decode('utf-8', errors='replace')
                raise RuntimeError(message or 'Remote operation failed: ' + str(result.returncode))
            if path:
                return path
            size = sink.tell()
            if size > MAX_REPLY:
                raise ValueError('Remote response exceeds 16 MiB')
            sink.seek(0)
            return sink.read()
    except BaseException:
        if path:
            path.unlink(missing_ok=True)
        raise
