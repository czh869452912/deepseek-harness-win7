"""First-use Documents policy using cancellable hidden Win7 native commands."""
import ntpath
import os
import posixpath
import re
import sys

from dsh.host.native_command_current import run_native_command
from dsh.workspace.current import fully_qualified_workspace_path


# Match the upstream MyDocuments + DoNotVerify lookup on the host account.
# Stock Win7 PowerShell runs on CLR 2, which lacks SpecialFolderOption. Use
# the same Shell call as the .NET Framework overload, including redirection
# and CSIDL_FLAG_DONT_VERIFY. Only the registry should create directories.
_WINDOWS_DOCUMENTS = r"""
$ErrorActionPreference = 'Stop'
$folder = [Environment+SpecialFolder]::MyDocuments
if ('System.Environment+SpecialFolderOption' -as [type]) {
    $directory = [Environment]::GetFolderPath($folder, [Environment+SpecialFolderOption]::DoNotVerify)
} else {
    $shell = Add-Type -Namespace Dsh -Name Documents -PassThru -MemberDefinition '
        [System.Runtime.InteropServices.DllImport("shell32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        public static extern int SHGetFolderPath(System.IntPtr owner, int folder, System.IntPtr token,
            int flags, System.Text.StringBuilder path);'
    $buffer = New-Object System.Text.StringBuilder 260
    $csidl = [int]$folder -bor 0x4000
    $hr = $shell::SHGetFolderPath([IntPtr]::Zero, $csidl, [IntPtr]::Zero, 0, $buffer)
    if ($hr -ge 0) { $directory = $buffer.ToString() }
}
# PowerShell 2 can prepend a BOM to redirected console output. Write exactly
# the path bytes so the first character is the drive letter or UNC separator.
if ($directory) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $bytes = $utf8.GetBytes($directory)
    [Console]::OpenStandardOutput().Write($bytes, 0, $bytes.Length)
}
"""


def validate_documents_directory(directory,platform=None):
    platform=sys.platform if platform is None else platform
    if not fully_qualified_workspace_path(directory,platform):
        raise ValueError("Documents directory must be fully qualified: '%s'"%directory)
    paths=ntpath if platform=='win32' else posixpath
    result=paths.normpath(directory)
    if platform!='win32':result='/'+result.lstrip('/')
    # Node normalize preserves a trailing separator and the UNC share root.
    unc_root=platform=='win32' and result.startswith('\\\\') and not ntpath.splitdrive(result)[1]
    if (directory.endswith(('\\','/')) if platform=='win32' else directory.endswith('/')) or unc_root:
        if not result.endswith(paths.sep):result+=paths.sep
    return result


async def default_workspace_directory(documents_directory,signal,internals=None):
    internals=internals or {};platform=internals.get('platform',sys.platform)
    paths=ntpath if platform=='win32' else posixpath
    signal.throwIfAborted();directory=documents_directory
    if directory is None:
        if platform=='darwin':command,args='osascript',['-e','POSIX path of (path to documents folder from user domain without folder creation)']
        elif platform=='win32':
            command,args='powershell.exe',['-NoLogo','-NoProfile','-NonInteractive','-Command',_WINDOWS_DOCUMENTS]
        elif platform=='linux':command,args='xdg-user-dir',['DOCUMENTS']
        else:raise RuntimeError('system Documents directory is unavailable on '+platform)
        run=internals.get('run')
        result=await run(command,args,signal,'hidden') if run is not None else await run_native_command(command,args,signal)
        directory=re.sub(r'[\r\n]+$','',result['stdout'])
        if not directory or (platform=='linux' and paths.normpath(directory)==internals.get('home',os.path.expanduser('~'))):
            raise RuntimeError('system Documents directory is unavailable')
    directory=validate_documents_directory(directory,platform);signal.throwIfAborted()
    return paths.join(directory,'deepseek-harness','default-workspace')
