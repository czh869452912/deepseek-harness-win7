"""Accounting completion alone cannot certify a terminated process range."""
import ctypes
from types import SimpleNamespace

import pytest

from dsh.subprocess.windows_process import Accounting, WindowsJobProcess


def test_zero_active_count_still_joins_retained_process_handles():
    process=WindowsJobProcess.__new__(WindowsJobProcess)
    process.job=1;process.process=2;process._termination_handles={10:3,11:4}
    states={3:0,4:0x102};closed=[]
    def query(job,kind,output,size,result):
        ctypes.cast(output,ctypes.POINTER(Accounting)).contents.active=0
        return True
    process.query=query
    process.api=SimpleNamespace(check=lambda value,name:value,WaitForSingleObject=lambda handle,timeout:states[handle],CloseHandle=closed.append)
    assert process.range_alive()
    states[4]=0
    assert not process.range_alive()
    process.close_handles()
    assert closed==[3,4,1,2] and not process._termination_handles


def test_job_termination_still_runs_when_member_observation_fails():
    process = WindowsJobProcess.__new__(WindowsJobProcess)
    process.job = 41
    calls = []

    def query(job, kind, output, size, result):
        assert job == 41 and kind == 3
        raise OSError('cannot observe Job members')

    def terminate(job, code):
        calls.append((job, code))
        return True

    process.query = query
    process.api = SimpleNamespace(kernel=SimpleNamespace(TerminateJobObject=terminate),
                                  check=lambda value, name: value)
    with pytest.raises(OSError, match='cannot observe Job members'):
        process.kill_range()
    assert calls == [(41, 1)]


def test_job_rechecks_membership_before_waiting_on_a_reused_pid():
    process = WindowsJobProcess.__new__(WindowsJobProcess)
    process.job = 41
    process.process = None
    process._termination_handles = {}
    closed = []
    sizes = []

    def query(job, kind, output, size, result):
        assert job == 41 and kind == 3
        values = output._obj
        sizes.append(len(values.ids))
        if len(sizes) == 1:
            # A partial member list requires a new snapshot before any adoption.
            values.assigned, values.listed = len(values.ids) + 1, len(values.ids)
        else:
            values.assigned = values.listed = 2
            values.ids[0], values.ids[1] = 21, 22
        return True

    def open_process(access, inherit, pid):
        assert not inherit
        return pid + 100

    def belongs(handle, job, output):
        assert job == 41
        ctypes.cast(output, ctypes.POINTER(ctypes.c_int)).contents.value = int(handle == 121)
        return True

    process.query = query
    process.api = SimpleNamespace(kernel=SimpleNamespace(OpenProcess=open_process), IsProcessInJob=belongs,
                                  check=lambda value, name: value, CloseHandle=closed.append)
    process._retain_termination_members()
    assert len(sizes) == 2 and sizes[1] > sizes[0]
    assert process._termination_handles == {21: 121} and closed == [122]
    process.close_handles()
    assert closed == [122, 121, 41]
