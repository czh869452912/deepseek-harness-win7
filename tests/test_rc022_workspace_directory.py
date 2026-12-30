import asyncio
import ctypes
import sys
from pathlib import Path

import pytest

from dsh.api.workspace_current import CurrentWorkspaceController
from dsh.api.workspace_directory_current import default_workspace_directory
from dsh.core.abort import AbortController
from dsh.core.session.json import UNDEFINED
from dsh.host.native_command_current import run_native_command
from scripts.rc022_workspace_directory_probe import observe
from tests.test_rc022_workspace_remote import remote
from tests.test_rc022_workspace_default import host


@pytest.mark.asyncio
async def test_documents_and_actual_default_remote_observations(tmp_path):
    rows=await observe(tmp_path);assert len(rows)==18
    assert rows[-2]['title']=='default-workspace' and rows[-2]['same'] and rows[-2]['sessions']==0
    assert rows[-1]['absent']


@pytest.mark.asyncio
async def test_windows_hidden_lookup_uses_powershell2_compatible_utf8_and_no_directory_creation():
    calls=[]
    async def run(command,args,signal,visibility):calls.append((command,args,visibility));return dict(stdout='D:\\文档\r\n',stderr='')
    result=await default_workspace_directory(None,AbortController().signal,dict(platform='win32',run=run))
    assert result=='D:\\文档\\deepseek-harness\\default-workspace'
    command,args,visibility=calls[0]
    assert command=='powershell.exe' and visibility=='hidden'
    assert args[:-1]==['-NoLogo','-NoProfile','-NonInteractive','-Command']
    assert 'New-Object System.Text.UTF8Encoding' in args[-1] and '::new' not in args[-1]
    assert 'DoNotVerify' in args[-1]


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires the Windows account Documents folder')
@pytest.mark.parametrize('legacy_clr', [False, True])
@pytest.mark.asyncio
async def test_windows_documents_matches_unverified_shell_path_on_both_clrs(legacy_clr):
    # Exercise the hidden child and its actual UTF-8 pipe. A mocked path cannot
    # detect a missing CLR type or a leading BOM in PowerShell 2 output.
    buffer = ctypes.create_unicode_buffer(260)
    hr = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0005 | 0x4000, None, 0, buffer)
    assert hr == 0 and buffer.value

    async def lookup(command, args, signal, visibility):
        assert visibility == 'hidden'
        if legacy_clr:
            # Run the actual CLR 2 branch on modern Windows CI too.
            available = "'System.Environment+SpecialFolderOption' -as [type]"
            assert args[-1].count(available) == 1
            args = args[:-1] + [args[-1].replace(available, '$false')]
        result = await run_native_command(command, args, signal)
        assert not result['stderr']
        assert result['stdout'].rstrip('\r\n') == buffer.value
        return result

    result = await default_workspace_directory(None, AbortController().signal, dict(run=lookup))
    assert result == str(Path(buffer.value) / 'deepseek-harness' / 'default-workspace')


@pytest.mark.asyncio
async def test_windows_documents_redirect_and_unavailable_lookup_never_guess_a_home():
    async def run(command, args, signal, visibility):
        return dict(stdout=output, stderr='')

    options = dict(platform='win32', run=run)
    signal = AbortController().signal
    output = '\\\\server\\share\\我的 文档\r\n'
    assert await default_workspace_directory(None, signal, options) == (
        '\\\\server\\share\\我的 文档\\deepseek-harness\\default-workspace')
    output = '\r\n'
    with pytest.raises(RuntimeError, match='unavailable'):
        await default_workspace_directory(None, signal, options)
    output = 'C:relative\r\n'
    with pytest.raises(ValueError, match='fully qualified'):
        await default_workspace_directory(None, signal, options)


@pytest.mark.asyncio
async def test_default_remote_caller_abort_and_timeout_leave_retryable_state(remote,tmp_path,monkeypatch):
    remote.host.live.clear();controller=remote.controller;controller.config['documentsLookupTimeoutMs']=10
    entered=asyncio.Event()
    async def held(directory,signal):entered.set();await signal.wait_aborted();signal.throwIfAborted()
    monkeypatch.setattr('dsh.api.workspace_current.default_workspace_directory',held)
    with pytest.raises(TimeoutError):await controller.initializeDefault(AbortController().signal)
    assert 'defaultWorkspaceId' not in remote.host.registry._state
    entered.clear();controller.config['documentsLookupTimeoutMs']=10000;caller=AbortController()
    work=asyncio.create_task(controller.initializeDefault(caller.signal));await entered.wait()
    reason=RuntimeError('caller ended');caller.abort(reason)
    with pytest.raises(RuntimeError) as caught:await work
    assert caught.value is reason and 'defaultWorkspaceId' not in remote.host.registry._state
    async def resolved(directory,signal):signal.throwIfAborted();return str(tmp_path/'default-workspace')
    monkeypatch.setattr('dsh.api.workspace_current.default_workspace_directory',resolved)
    first=await controller.initializeDefault(AbortController().signal)
    aborted=AbortController();aborted.abort()
    assert await controller.initializeDefault(aborted.signal)==first
    await controller.delete(dict(workspaceId=first['workspace']['workspaceId']))
    assert await controller.initializeDefault(aborted.signal) is UNDEFINED


@pytest.mark.asyncio
async def test_actual_native_lookup_cancellation_reaps_process(tmp_path):
    signal=AbortController()
    task=asyncio.create_task(run_native_command(sys.executable,['-c','import time; time.sleep(30)'],signal.signal))
    # Let process creation settle; cancellation is also safe if it wins startup.
    await asyncio.sleep(.1);reason=RuntimeError('stop lookup');signal.abort(reason)
    with pytest.raises(RuntimeError) as caught:await asyncio.wait_for(task,3)
    assert caught.value is reason


@pytest.mark.parametrize('value',[0,-1,1.5,'100'])
def test_lookup_deadline_configuration_requires_positive_integer(value):
    with pytest.raises(Exception):CurrentWorkspaceController.Config(dict(documentsLookupTimeoutMs=value))
