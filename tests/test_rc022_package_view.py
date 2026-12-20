import asyncio
import json
from pathlib import Path
import sys
import pytest
from scripts.rc022_package_view_probe import observe
from scripts import rc022_package_view_probe as probe
from dsh.boot.plugin_package_view import view_profile_package
from tests.waiting_process import publish_pids, wait_for_pids, waiting_command


@pytest.mark.asyncio
@pytest.mark.parametrize('startup_delay', [0, .25])
async def test_owned_package_view_execution_environment_and_deadlines(tmp_path, monkeypatch, startup_delay):
    if startup_delay:
        monkeypatch.setattr(probe, 'PROGRAM', 'import time; time.sleep(.25)\n'+probe.PROGRAM)
    rows={row['name']:row['result'] for row in await observe(tmp_path)}
    assert len(rows)==9
    assert rows['normal']['stdout']['args']==['view','@scope/pkg@^1.0','name','version','dsh','--json','--config.fetch-retries=0']
    assert rows['registry']['stdout']['args'][-2:] == ['--registry=https://corp.example/','--config.fetch-retries=0']
    assert rows['normal']['stdout']['environment']['DSH_PRIVATE_VALUE'] is None
    assert rows['normal']['stdout']['environment']['EXAMPLE_SESSION_TOKEN'] is None
    assert rows['environment']['stdout']['environment']['EXPLICIT_SECRET']=='explicit'
    assert rows['environment']['stdout']['environment']['DSH_PRIVATE_VALUE']=='explicit'
    assert rows['failure']['exitCode']==7 and rows['failure']['stderr']=='registry unavailable'
    assert rows['lines']['stdout']=='one\r\n' and rows['lines']['stderr']=='two\n'
    assert rows['slow']['timedOut'] and rows['slow']['exitCode'] is None
    assert not rows['cancel']['timedOut'] and rows['cancel']['exitCode'] is None
    assert rows['slow']['stdout']==rows['cancel']['stdout']==''
    assert rows['pre-cancel']==dict(exitCode=None,stdout='',stderr='',timedOut=False)
    assert rows['missing']==dict(launchFailed=True)
    absent=await view_profile_package(str(tmp_path),'pkg',dict(command=str(tmp_path/'absent.exe'),fields=[],timeoutMs=2000))
    assert absent['cause'].code=='ENOENT'


def test_waiting_process_publishes_only_complete_pids(tmp_path, monkeypatch):
    pidfile = tmp_path / 'pids.json'

    def split_write(path, data, *, encoding):
        with path.open('w', encoding=encoding) as stream:
            assert not pidfile.exists()
            stream.write(data[:2])
            stream.flush()
            assert not pidfile.exists()
            stream.write(data[2:])

    monkeypatch.setattr(Path, 'write_text', split_write)
    publish_pids(pidfile, [123, 456])
    assert json.loads(pidfile.read_text(encoding='utf-8')) == [123, 456]
    assert list(tmp_path.iterdir()) == [pidfile]


@pytest.mark.asyncio
async def test_failed_readiness_reaps_the_waiting_task(tmp_path):
    pidfile = tmp_path / 'pid.json'
    pidfile.write_text('', encoding='utf-8')
    task = asyncio.create_task(asyncio.sleep(30))
    with pytest.raises(json.JSONDecodeError):
        await wait_for_pids(task, pidfile)
    assert task.cancelled()


@pytest.mark.asyncio
async def test_package_view_task_cancellation_reaps_child_before_return(tmp_path):
    pidfile=tmp_path/'pid.json'
    command, *args = waiting_command(pidfile)
    task=asyncio.create_task(view_profile_package(str(tmp_path),'pkg',dict(command=command,args=args,fields=[],timeoutMs=10000)))
    pid = await wait_for_pids(task, pidfile)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    if sys.platform=='win32':
        import ctypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong]
        kernel.OpenProcess.restype=ctypes.c_void_p
        process=kernel.OpenProcess(0x100000,False,pid)
        if process:
            kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
            kernel.CloseHandle.argtypes=[ctypes.c_void_p]
            try:assert kernel.WaitForSingleObject(process,0)==0
            finally:kernel.CloseHandle(process)
    else:
        import os
        with pytest.raises(ProcessLookupError):os.kill(pid,0)
