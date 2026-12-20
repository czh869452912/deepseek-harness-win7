"""Real blocking peers for cancellation and process ownership tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def waiting_command(pidfile, *, seconds=30, tree_stream=None):
    """Return argv for a waiting process, optionally with a pipe-holding child."""
    return [sys.executable, str(Path(__file__).resolve()), str(pidfile), str(seconds), tree_stream or 'none']


def publish_pids(path, pids):
    # The owner may cancel the whole Job the moment this name becomes visible.
    # Close the complete file before publishing it in the same directory.
    pending = path.with_name(path.name + '.tmp')
    pending.write_text(json.dumps(pids), encoding='utf-8')
    pending.replace(path)


async def wait_for_pids(task, pidfile, *, run_record=None, attempts=200, interval=.01):
    """Reap the test process even when readiness or decoding fails."""
    import asyncio

    try:
        for _ in range(attempts):
            if pidfile.is_file() and (run_record is None or run_record.is_file()):
                return json.loads(pidfile.read_text(encoding='utf-8'))
            if task.done():
                await task
                break
            await asyncio.sleep(interval)
        raise AssertionError('process did not publish its readiness record: %s' % pidfile)
    except BaseException:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


if __name__ == '__main__':
    # Package managers and Git may append their own arguments.
    pidfile, seconds, stream = sys.argv[1:4]
    pids = os.getpid()
    if stream != 'none':
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        pids = [pids, child.pid]
        print('started', file={'stdout': sys.stdout, 'stderr': sys.stderr}[stream], flush=True)
    publish_pids(Path(pidfile), pids)
    time.sleep(float(seconds))
