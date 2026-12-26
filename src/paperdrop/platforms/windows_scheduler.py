"""Per-user Windows Task Scheduler 2.0 integration for the installed bundle.

The task is the durable schedule (including pause), not the portable config's
schedule stanza. Nothing reconciles/recreates tasks on startup or source saves.
"""
from __future__ import annotations

import base64
import ctypes as ct
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as et
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from ..errors import PaperDropError
from ..lock import FileLock

APP_ID = '5AD8237C-B81D-4476-AF83-48B3BA63874B'  # Inno's existing per-user AppId
NS = 'http://schemas.microsoft.com/windows/2004/02/mit/task'
XML = {'t': NS}
DAILY = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z')
BOUNDARY = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:00)(?:\.0+)?\Z')
DURATION = re.compile(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?\Z', re.ASCII)
SID = re.compile(r'S-1(?:-[0-9]+)+\Z')
NONCE = re.compile(r'[0-9a-f]{32}\Z')
SMOKE_CHILD = '--schedule-smoke-child'
SCHEDULED_RUN = '--scheduled-run'
DISABLED_HRESULT = '0x80041326'  # SCHED_E_TASK_DISABLED


class ScheduleError(PaperDropError):
    pass


class SchedulerAPIError(ScheduleError):
    def __init__(self, stage, hresult=None, *, uncertain=False):
        self.hresult = hresult
        suffix = (' (%s)' % hresult) if hresult else ''
        super().__init__('Task Scheduler: ' + stage + suffix +
                         ('; the request outcome is unknown' if uncertain else ''))


# A fixed, noninteractive transport for the native Schedule.Service COM API.
# Data goes through stdin, never through the command line/script. The registered
# action is an Exec of PaperDrop.exe itself, not a PowerShell or shell command.
# https://learn.microsoft.com/windows/win32/taskschd/taskfolder-registertask
_BRIDGE = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
function Code($problem) {
    '{0:X8}' -f $problem.HResult
}
function FindTask {
    try { $folder.GetTask([string]$request.name) }
    catch {
        for ($e = $_.Exception; $null -ne $e; $e = $e.InnerException) {
            if ((Code $e) -eq '80070002') { return $null }
        }
        throw
    }
}
function CheckPrevious($task) {
    if ($null -eq $task -or -not [string]::Equals([string]($task.Xml),
            [string]$request.previous, [StringComparison]::Ordinal)) {
        throw 'Task changed since readback'
    }
}
function AsSid($value) {
    if (!$value) { return '' }
    if ($value -match '^S-1(-[0-9]+)+$') { return $value }
    try { ([System.Security.Principal.NTAccount]::new($value)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value }
    catch [System.Security.Principal.IdentityNotMappedException] { '' }
}
function Snapshot($task) {
    if ($null -eq $task) { return $null }
    $raw = [string]($task.Xml)
    $doc = [xml]$raw
    $ns = [System.Xml.XmlNamespaceManager]::new($doc.NameTable)
    $ns.AddNamespace('t', 'http://schemas.microsoft.com/windows/2004/02/mit/task')
    $p = $doc.SelectSingleNode('/t:Task/t:Principals/t:Principal/t:UserId', $ns)
    $l = $doc.SelectSingleNode('/t:Task/t:Triggers/t:LogonTrigger/t:UserId', $ns)
    @{
        xml = $raw; enabled = [bool]$task.Enabled; state = [int]$task.State
        principal_sid = (AsSid ($p.InnerText)); logon_sid = (AsSid ($l.InnerText))
        last_result = [long]$task.LastTaskResult
        last_run = ([datetime]$task.LastRunTime).ToString('s')
        next_run = ([datetime]$task.NextRunTime).ToString('s')
        running = $(if ($request.instances) { [int]($task.GetInstances(0).Count) } else { $null })
    }
}
$stage = 'read request'
try {
    $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
    $stage = 'current Windows identity'
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $result = @{}
    if ($sid -ne $request.sid) { throw 'Identity changed' }
    $stage = 'connect to local service'
    $service = New-Object -ComObject 'Schedule.Service'
    $service.Connect()
    $folder = $service.GetFolder('\')
    $stage = 'read task'
    $task = FindTask
    switch -CaseSensitive ($request.op) {
        'read' { $result.task = Snapshot $task }
        'create' {
            $stage = 'register new task (name may already be occupied)'
            if ($null -ne $task) { throw 'Task already exists' }
            $null = $folder.RegisterTask([string]$request.name, [string]$request.xml,
                0x22, $sid, $null, 3, $null) # CREATE | IGNORE_REGISTRATION_TRIGGERS
        }
        'update' {
            $stage = 'update owned task (may have changed since readback)'
            CheckPrevious $task
            $null = $folder.RegisterTask([string]$request.name, [string]$request.xml,
                0x24, $sid, $null, 3, $null) # UPDATE | IGNORE_REGISTRATION_TRIGGERS
        }
        'enabled' {
            $stage = 'set task enabled flag (may have changed since readback)'
            CheckPrevious $task
            $task.Enabled = [bool]$request.enabled
        }
        'remove' {
            $stage = 'delete owned task (may have changed since readback)'
            if ($null -ne $task) {
                CheckPrevious $task
                $folder.DeleteTask([string]$request.name, 0)
            }
        }
        'run-smoke' {
            $stage = 'run isolated interactive task'
            if ($request.name -cnotmatch '^PaperDrop-Smoke-[0-9a-f]{32}$') { throw 'Not smoke' }
            CheckPrevious $task
            $null = $task.Run($null)
        }
        'stop-smoke' {
            $stage = 'stop isolated interactive task'
            if ($request.name -cnotmatch '^PaperDrop-Smoke-[0-9a-f]{32}$') { throw 'Not smoke' }
            CheckPrevious $task
            if ($task.GetInstances(0).Count -gt 0) { $task.Stop(0) }
        }
        default { throw 'Unknown operation' }
    }
    $result.ok = $true
} catch {
    $code = Code $_.Exception
    for ($e = $_.Exception; $null -ne $e; $e = $e.InnerException) {
        if ($e -is [System.Runtime.InteropServices.COMException]) { $code = Code $e; break }
    }
    # Fixed stage and HRESULT only: no username, filenames, raw task XML, or tokens.
    $result = @{ok = $false; stage = $stage; hresult = ('0x' + $code)}
}
[Console]::WriteLine(($result | ConvertTo-Json -Compress -Depth 5))
'''


def _powershell():
    get_dir = ct.WinDLL('kernel32', use_last_error=True).GetSystemDirectoryW
    get_dir.argtypes = (ct.c_wchar_p, ct.c_uint32)
    get_dir.restype = ct.c_uint32
    buf = ct.create_unicode_buffer(32768)
    if not 0 < get_dir(buf, len(buf)) < len(buf):
        raise ct.WinError(ct.get_last_error())
    return Path(buf.value) / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'


def _bridge(op, **values):
    code = base64.b64encode(_BRIDGE.encode('utf-16-le')).decode('ascii')
    try:
        system_ps = _powershell()
        result = subprocess.run([str(system_ps), '-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand', code],
                                executable=str(system_ps), cwd=system_ps.parent, shell=False,
                                input=json.dumps(dict(values, op=op)).encode('ascii'),
                                capture_output=True, timeout=15, creationflags=0x08000000)  # CREATE_NO_WINDOW
    except subprocess.TimeoutExpired:
        raise SchedulerAPIError('timed out during ' + op, uncertain=True) from None
    except OSError as error:
        raise SchedulerAPIError('could not start system PowerShell', str(error.winerror)
                                if getattr(error, 'winerror', None) else None) from None
    try:
        response = json.loads(result.stdout.decode('utf-8-sig'))
        if not isinstance(response, dict) or not isinstance(response.get('ok'), bool):
            raise ValueError()
    except (UnicodeError, ValueError):
        raise SchedulerAPIError('invalid COM bridge response during %s (exit %d)' % (op, result.returncode),
                                uncertain=True) from None
    if result.returncode:
        raise SchedulerAPIError('COM bridge exited %d during %s' % (result.returncode, op), uncertain=True)
    if not response['ok']:
        raise SchedulerAPIError(response['stage'], response['hresult'])
    return response


def _native(dll, name, result, *args):
    call = getattr(ct.WinDLL(dll, use_last_error=True), name)
    call.argtypes, call.restype = args, result
    return call


def current_sid():
    ptr, dword, win_bool = ct.c_void_p, ct.c_uint32, ct.c_int32
    process = _native('kernel32', 'GetCurrentProcess', ptr)
    open_token = _native('advapi32', 'OpenProcessToken', win_bool, ptr, dword, ct.POINTER(ptr))
    token_info = _native('advapi32', 'GetTokenInformation', win_bool, ptr, dword, ptr, dword, ct.POINTER(dword))
    sid_to_string = _native('advapi32', 'ConvertSidToStringSidW', win_bool, ptr, ct.POINTER(ptr))
    close = _native('kernel32', 'CloseHandle', win_bool, ptr)
    free = _native('kernel32', 'LocalFree', ptr, ptr)
    token, text = ptr(), ptr()
    length = dword()
    if not open_token(process(), 0x0008, ct.byref(token)):  # TOKEN_QUERY
        raise ScheduleError('OpenProcessToken failed (Win32 %d).' % ct.get_last_error())
    try:
        if token_info(token, 1, None, 0, ct.byref(length)) or ct.get_last_error() != 122:
            raise ScheduleError('Could not size the Windows TokenUser.')
        buf = ct.create_string_buffer(length.value)
        if not token_info(token, 1, buf, length, ct.byref(length)):  # TokenUser
            raise ScheduleError('GetTokenInformation failed (Win32 %d).' % ct.get_last_error())
        raw_sid = ct.cast(buf, ct.POINTER(ptr))[0]  # first field of TOKEN_USER
        if not sid_to_string(raw_sid, ct.byref(text)):
            raise ScheduleError('ConvertSidToStringSid failed (Win32 %d).' % ct.get_last_error())
        sid = ct.wstring_at(text)
    finally:
        if text:
            free(text)
        close(token)
    if not SID.fullmatch(sid):
        raise ScheduleError('Could not determine the current Windows user SID.')
    # Do not authorize a service account even when invoked outside the installer.
    if sid in {'S-1-5-18', 'S-1-5-19', 'S-1-5-20'} or sid.startswith(('S-1-5-80-', 'S-1-5-82-')):
        raise ScheduleError('PaperDrop tasks require a Windows user, not a service identity.')
    return sid


def interactive_session():
    session = ct.c_uint32()
    query = _native('kernel32', 'ProcessIdToSessionId', ct.c_int32, ct.c_uint32, ct.POINTER(ct.c_uint32))
    if not query(os.getpid(), ct.byref(session)) or session.value == 0:
        raise ScheduleError('The process is not in an interactive Windows session.')
    return session.value


def local_app_dir():
    """FOLDERID_LocalAppData for the current user; not an inherited env override."""
    shell = ct.WinDLL('shell32')
    ole = ct.WinDLL('ole32')
    guid = (ct.c_ubyte * 16).from_buffer_copy(UUID('F1B32785-6FBA-4FCF-9D55-7B8E7F157091').bytes_le)
    shell.SHGetKnownFolderPath.argtypes = (ct.c_void_p, ct.c_uint32, ct.c_void_p, ct.POINTER(ct.c_void_p))
    shell.SHGetKnownFolderPath.restype = ct.c_int32
    ole.CoTaskMemFree.argtypes = (ct.c_void_p,)
    ole.CoTaskMemFree.restype = None
    value = ct.c_void_p()
    try:
        result = shell.SHGetKnownFolderPath(ct.byref(guid), 0, None, ct.byref(value))
        if result < 0 or not value:
            raise ScheduleError('LocalAppData lookup failed (0x%08X).' % (result & 0xffffffff))
        return Path(ct.wstring_at(value)) / 'PaperDrop'
    finally:
        if value:
            ole.CoTaskMemFree(value)


def require_path(path):
    # IExecAction caches expanded environment variables. Do not let raw syntax
    # in a filename turn into expansion or task parameter substitution.
    text = str(path)
    if (not path.is_absolute() or not re.fullmatch(r'[A-Za-z]:', path.drive)
            or '%' in text or '$(' in text or any(ord(c) < 32 for c in text)
            or len(text.encode('utf-16-le')) // 2 > 260):
        raise ScheduleError('Task Scheduler requires a safe absolute local Windows path (at most 260 characters).')
    return path


def bundle_exe(*, installed=False):
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        raise ScheduleError('Scheduling requires the installed Windows PaperDrop executable.')
    path = require_path(Path(sys.executable).resolve(strict=True))
    if path.name.lower() != 'paperdrop.exe' or not path.is_file():
        raise ScheduleError('Expected PaperDrop.exe.')
    drive_type = ct.WinDLL('kernel32').GetDriveTypeW
    drive_type.argtypes = (ct.c_wchar_p,)
    drive_type.restype = ct.c_uint32
    if drive_type(path.anchor) != 3:  # DRIVE_FIXED, not a network or removable drive
        raise ScheduleError('PaperDrop.exe must be installed on a fixed local drive.')
    if installed:
        import winreg

        key = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{' + APP_ID + '}_is1'
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
                directory, kind = winreg.QueryValueEx(handle, 'Inno Setup: App Path')
            if kind == winreg.REG_SZ and require_path(Path(directory)).resolve(strict=True) == path.parent:
                return path
        except (OSError, ValueError):
            pass
        raise ScheduleError('Scheduling requires this copy to be registered by the current-user PaperDrop installer.')
    return path


def installed_config():
    from ..paths import default_config_file

    canonical = local_app_dir() / 'config.json'
    if (os.environ.get('PAPERDROP_HOME') or os.environ.get('PAPERDROP_CONFIG')
            or default_config_file().resolve() != canonical.resolve()):
        raise ScheduleError('Automatic changes require the default Windows settings location (no overrides).')
    return canonical


def _at(now, daily_time):
    if not isinstance(daily_time, str) or not DAILY.fullmatch(daily_time):
        raise ValueError('每日时间须为 24 小时制 HH:MM / Daily time must be HH:MM (24-hour).')
    hour, minute = map(int, daily_time.split(':'))
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=None)


def due(now, daily_time):
    return now.replace(tzinfo=None) >= _at(now, daily_time)


def first_boundary(now, daily_time):
    # No past or imminent calendar activation during a settings save. A login
    # later today can still check once the chosen wall-clock time has passed.
    candidate = _at(now, daily_time)
    cutoff = now.replace(tzinfo=None) + dt.timedelta(minutes=1)
    while candidate <= cutoff:
        candidate += dt.timedelta(days=1)
    return candidate.isoformat(timespec='seconds')  # deliberately no UTC offset


def _element(root, tag, value=None, **attrs):
    node = et.SubElement(root, tag, attrs)
    node.text = value
    return node


def _get(root, path, default=''):
    return root.findtext('/'.join('t:' + part for part in path.split('/')), default, XML)


def _children(root, path):
    node = root.find('t:' + path, XML)
    return [n.tag for n in node] if node is not None else []


def _tags(*names):
    return ['{%s}%s' % (NS, name) for name in names]


def _path_equal(left, right):
    # Task Scheduler can normalize path spelling/case. Do not resolve another
    # supplied target or follow filesystem links to decide ownership.
    return left.lower() == str(right).lower()


def _local_boundary(text):
    match = BOUNDARY.fullmatch(text)
    if match:
        try:
            return dt.datetime.fromisoformat(match[1])
        except ValueError:
            pass
    return None


def _duration(text):
    match = DURATION.fullmatch(text or '')
    if match and any(match.groups()):
        d, h, m, s = (int(part or 0) for part in match.groups())
        return ((d * 24 + h) * 60 + m) * 60 + s
    return None


def _setting_equal(actual, expected):
    if expected == 'true':
        return actual in ('true', '1')
    if expected == 'false':
        return actual in ('false', '0')
    if expected.startswith('PT'):
        return _duration(actual) == _duration(expected)
    return actual == expected


@dataclass(frozen=True)
class Task:
    name: str
    sid: str
    exe: Path
    arguments: str = SCHEDULED_RUN
    smoke: bool = False

    @property
    def marker(self):
        return 'PaperDrop:' + APP_ID + ':' + self.name

    def definition(self, boundary, enabled):
        root = et.Element('Task', {'xmlns': NS, 'version': '1.3'})
        registration = _element(root, 'RegistrationInfo')
        _element(registration, 'Source', self.marker)
        _element(registration, 'Description', 'PaperDrop isolated smoke test' if self.smoke else
                 'PaperDrop daily wallpaper (current Windows user)')
        triggers = _element(root, 'Triggers')
        calendar = _element(triggers, 'CalendarTrigger')
        _element(calendar, 'StartBoundary', boundary)
        _element(_element(calendar, 'ScheduleByDay'), 'DaysInterval', '1')
        logon = _element(triggers, 'LogonTrigger')
        if self.smoke:
            _element(logon, 'StartBoundary', boundary)  # smoke must use actual Run, not a coincident logon
        _element(logon, 'UserId', self.sid)
        principal = _element(_element(root, 'Principals'), 'Principal', id='PaperDropUser')
        _element(principal, 'UserId', self.sid)
        _element(principal, 'LogonType', 'InteractiveToken')
        _element(principal, 'RunLevel', 'LeastPrivilege')
        settings = _element(root, 'Settings')
        for key, value in self.settings.items():
            _element(settings, key, value)
        _element(settings, 'Enabled', 'true' if enabled else 'false')
        action = _element(_element(root, 'Actions', Context='PaperDropUser'), 'Exec')
        _element(action, 'Command', str(self.exe))
        _element(action, 'Arguments', self.arguments)
        _element(action, 'WorkingDirectory', str(self.exe.parent))
        return et.tostring(root, encoding='unicode')

    @property
    def settings(self):
        return {'MultipleInstancesPolicy': 'IgnoreNew', 'DisallowStartIfOnBatteries': 'false',
                'StopIfGoingOnBatteries': 'false', 'RunOnlyIfIdle': 'false', 'WakeToRun': 'false',
                'RunOnlyIfNetworkAvailable': 'false',
                'StartWhenAvailable': 'false', 'AllowStartOnDemand': 'true' if self.smoke else 'false',
                'ExecutionTimeLimit': 'PT2M' if self.smoke else 'PT30M'}

    def owns(self, snapshot):
        if snapshot is None or snapshot.get('principal_sid') != self.sid:
            return False
        root = et.fromstring(snapshot['xml'])
        return (root.tag == _tags('Task')[0] and _get(root, 'RegistrationInfo/Source') == self.marker
                and _children(root, 'Principals') == _tags('Principal')
                and _children(root, 'Actions') == _tags('Exec')
                and _path_equal(_get(root, 'Actions/Exec/Command'), self.exe)
                and _get(root, 'Actions/Exec/Arguments') == self.arguments
                and _path_equal(_get(root, 'Actions/Exec/WorkingDirectory'), self.exe.parent))

    def validate(self, snapshot, *, boundary=None, enabled=None):
        if not self.owns(snapshot):
            raise ScheduleError('Task name is occupied by a task not owned by this PaperDrop installation.'
                                if snapshot is not None else 'The PaperDrop task is missing.')
        root = et.fromstring(snapshot['xml'])
        principal = 'Principals/Principal/'
        calendar, logon = 'Triggers/CalendarTrigger/', 'Triggers/LogonTrigger/'
        actual_boundary = _local_boundary(_get(root, calendar + 'StartBoundary'))
        login_boundary = _get(root, logon + 'StartBoundary')
        defaults = {'MultipleInstancesPolicy': 'IgnoreNew', 'RunOnlyIfIdle': 'false', 'WakeToRun': 'false',
                    'RunOnlyIfNetworkAvailable': 'false', 'StartWhenAvailable': 'false', 'AllowStartOnDemand': 'true'}
        actual_enabled = snapshot['enabled']
        context = root.find('t:Actions', XML).get('Context')
        # Check effective task properties; Scheduler may omit schema defaults.
        if (context != root.find('t:Principals/t:Principal', XML).get('id')
                or _get(root, principal + 'LogonType') != 'InteractiveToken'
                or _get(root, principal + 'RunLevel', 'LeastPrivilege') != 'LeastPrivilege'
                or _get(root, principal + 'GroupId')
                or root.find('t:Principals/t:Principal/t:RequiredPrivileges', XML) is not None
                or sorted(_children(root, 'Triggers')) != sorted(_tags('CalendarTrigger', 'LogonTrigger'))
                or snapshot['logon_sid'] != self.sid or _get(root, calendar + 'ScheduleByDay/DaysInterval') != '1'
                or actual_boundary is None or (boundary is not None and _local_boundary(boundary) != actual_boundary)
                or (_local_boundary(login_boundary) != actual_boundary if self.smoke else bool(login_boundary))
                or any(_duration(_get(root, tag, 'PT0S')) != 0 for tag in (logon + 'Delay', calendar + 'RandomDelay'))
                or any(not _setting_equal(_get(root, 'Settings/' + key, defaults.get(key)), expected)
                       for key, expected in self.settings.items())
                or root.find('t:Settings/t:RestartOnFailure', XML) is not None
                or not _setting_equal(_get(root, 'Settings/Enabled', 'true'), 'true' if actual_enabled else 'false')
                or (enabled is not None and enabled != actual_enabled)):
            raise ScheduleError('The registered task did not match the expected action, user, triggers or settings.')
        for trigger in ('CalendarTrigger', 'LogonTrigger'):
            node = root.find('t:Triggers/t:' + trigger, XML)
            if (_get(node, 'Enabled', 'true') not in ('true', '1') or
                    any(node.find('t:' + key, XML) is not None for key in ('Repetition', 'EndBoundary'))):
                raise ScheduleError('The registered task has unexpected trigger restrictions.')
        return actual_boundary.strftime('%H:%M')


class Scheduler:
    def __init__(self, task, *, call=_bridge):
        self.task, self._bridge = task, call

    def _call(self, op, **values):
        return self._bridge(op, name=self.task.name, sid=self.task.sid, **values)

    def read(self, *, instances=False):
        return self._call('read', instances=instances)['task']

    def status(self):
        snapshot = self.read()
        if snapshot is None:
            return {'kind': 'missing'}
        return self._status(snapshot)

    def _status(self, snapshot):
        daily_time = self.task.validate(snapshot)
        return {'kind': 'enabled' if snapshot['enabled'] else 'paused', 'daily_time': daily_time,
                'running': snapshot['state'] == 4,
                'next_run': (snapshot['next_run'] if snapshot['enabled'] and snapshot['next_run'] >= '1901' else None),
                'last_result': ('0x%08X' % (snapshot['last_result'] & 0xffffffff)
                                if snapshot['last_run'] >= '1901' else None)}

    def _owned(self, snapshot):
        if not self.task.owns(snapshot):
            raise ScheduleError('Refusing to modify a task not owned by this PaperDrop installation.')
        return snapshot['xml']

    def _rollback(self, old, cause):
        # Retry only with freshly read, still-owned XML; never delete/overwrite
        # a replacement or use CREATE_OR_UPDATE. A timed-out RPC is not proof
        # of failure. The UI must refresh even if compensation appears to work.
        try:
            current = self.read()
            if current is not None:
                current_xml = self._owned(current)
                if old is None:
                    self._call('remove', previous=current_xml)
                elif current_xml != old['xml']:
                    self._call('update', previous=current_xml, xml=old['xml'])
            result = self.read()
            if ((old is None and result is not None) or
                    (old is not None and (result is None or result['xml'] != old['xml']
                                          or result['enabled'] != old['enabled']))):
                raise ScheduleError('previous state could not be verified')
        except Exception as cleanup:
            raise ScheduleError('%s; rollback incomplete: %s. Refresh settings or inspect Task Scheduler.'
                                % (cause, cleanup)) from cause
        raise ScheduleError('%s; previous task state verified on rollback. Refresh before retrying.' % cause) from cause

    def change(self, action, *, daily_time=None, now=None, expected_time=None):
        old = self.read()
        if action == 'enable':
            if old is not None:
                self.task.validate(old)  # preserve the more precise foreign-task error
                raise ValueError('An existing task must be paused, resumed, or edited, not enabled again.')
            boundary = first_boundary(now or dt.datetime.now(), daily_time)
            try:
                # Stage and verify a disabled task before making it runnable.
                self._call('create', xml=self.task.definition(boundary, False))
                staged = self.read()
                self.task.validate(staged, boundary=boundary, enabled=False)
                self._call('enabled', previous=staged['xml'], enabled=True)
                checked = self.read()
                self.task.validate(checked, boundary=boundary, enabled=True)
                return self._status(checked)
            except Exception as error:
                self._rollback(old, error)
        if action not in {'pause', 'resume', 'set_time'}:
            raise ValueError('Unknown schedule operation.')
        current_time = self.task.validate(old)
        if expected_time is not None and current_time != expected_time:
            raise ValueError('The task time changed; refresh settings before editing.')
        boundary = _get(et.fromstring(old['xml']), 'Triggers/CalendarTrigger/StartBoundary')
        enabled = old['enabled']
        if action == 'set_time':
            boundary = first_boundary(now or dt.datetime.now(), daily_time)
            if current_time == daily_time:
                return self._status(old)
        elif enabled == (action == 'resume'):
            return self._status(old)
        else:
            enabled = action == 'resume'
        try:
            if action == 'set_time':
                self._call('update', previous=old['xml'], xml=self.task.definition(boundary, enabled))
            else:
                self._call('enabled', previous=old['xml'], enabled=enabled)
            checked = self.read()
            self.task.validate(checked, boundary=boundary, enabled=enabled)
            return self._status(checked)
        except Exception as error:
            self._rollback(old, error)

    def remove(self):
        snapshot = self.read(instances=True)
        if snapshot is None:
            return
        previous = self._owned(snapshot)
        if not self.task.smoke and (snapshot['running'] or snapshot['state'] in (2, 4)):
            raise ScheduleError('A scheduled check is queued or running; wait for it to finish and retry removal.')
        self._call('remove', previous=previous)
        if self.read() is not None:
            raise ScheduleError('Could not verify task removal; inspect Task Scheduler.')


def production_scheduler(*, installed=True):
    import hashlib

    exe = bundle_exe(installed=installed)
    sid = current_sid()
    location = hashlib.sha256(str(exe).lower().encode('utf-8')).hexdigest()[:24]
    return Scheduler(Task('PaperDrop-Daily-' + sid + '-' + location, sid, exe))


# A filesystem lock serializes PaperDrop's own task writers across browsers and
# the uninstaller. The bridge additionally compares exact prior XML immediately
# before each write to catch external edits; COM has no conditional mutation API.
def schedule_lock():
    return FileLock(local_app_dir() / 'schedule.lock')


def smoke_child(path, nonce):
    if (not path.is_absolute() or not NONCE.fullmatch(nonce) or path.name != 'child.json'
            or path.parent.name != 'PaperDrop-Smoke-' + nonce):
        return 2
    # Exclusive, no settings/feeds/wallpaper, no UI, no silent fallback.
    data = {'nonce': nonce, 'sid': current_sid(), 'session': interactive_session()}
    with path.open('x', encoding='utf-8') as handle:
        json.dump(data, handle)
    return 0


def smoke_error(error):
    if isinstance(error, ScheduleError):
        return str(error)
    winerror = getattr(error, 'winerror', None)
    return 'Smoke infrastructure failure: %s%s' % (type(error).__name__,
                                                   ' (Win32 %d)' % winerror if winerror else '')


def smoke(report, directory, *, timeout=35):
    """Use Scheduler COM and an independent EXE child; no production state."""
    exe, sid, nonce = bundle_exe(), current_sid(), uuid4().hex
    with tempfile.TemporaryDirectory(prefix='paperdrop-task-smoke-', dir=directory) as workspace:
        isolation = Path(workspace) / ('PaperDrop-Smoke-' + nonce)
        isolation.mkdir()
        child = require_path(isolation / 'child.json')
        args = subprocess.list2cmdline([SMOKE_CHILD, str(child), nonce])
        scheduler = Scheduler(Task('PaperDrop-Smoke-' + nonce, sid, exe, args, smoke=True))
        boundary = (dt.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
                    + dt.timedelta(days=2)).isoformat(timespec='seconds')
        failure = None
        try:
            if scheduler.read() is not None:
                raise ScheduleError('Isolated smoke task name unexpectedly occupied.')
            scheduler._call('create', xml=scheduler.task.definition(boundary, True))
            snapshot = scheduler.read()
            daily_time = scheduler.task.validate(snapshot, boundary=boundary, enabled=True)
            report['registered'] = True
            scheduler.change('pause')
            paused = scheduler.read()
            scheduler.task.validate(paused, boundary=boundary, enabled=False)
            try:
                scheduler._call('run-smoke', previous=paused['xml'])
            except SchedulerAPIError as error:
                if error.hresult != DISABLED_HRESULT:
                    raise
            else:
                raise ScheduleError('Task Scheduler accepted an explicit run of the paused smoke task.')
            if child.exists():
                raise ScheduleError('The smoke child unexpectedly ran while paused.')
            report['pause_verified'] = True
            scheduler.change('resume')
            ready = scheduler.read()
            if scheduler.task.validate(ready, boundary=boundary, enabled=True) != daily_time:
                raise ScheduleError('Smoke task time changed after resume.')
            report['resume_verified'] = True
            scheduler._call('run-smoke', previous=ready['xml'])
            deadline = time.monotonic() + timeout
            observed = None
            while time.monotonic() < deadline:
                observed = scheduler.read(instances=True)
                if (observed and observed['last_run'] != ready['last_run']
                        and observed['running'] == 0 and observed['state'] not in (2, 4)):
                    if observed['last_result'] != 0:
                        raise ScheduleError('Smoke task child failed (result 0x%08X).'
                                            % (observed['last_result'] & 0xffffffff))
                    if child.exists():
                        receipt = json.loads(child.read_text(encoding='utf-8'))
                        if (receipt.get('nonce') != nonce or receipt.get('sid') != sid
                                or type(receipt.get('session')) is not int or receipt['session'] <= 0):
                            raise ScheduleError('Invalid smoke child receipt, Windows user or interactive session.')
                        report['executed'] = True
                        break
                time.sleep(0.25)
            if not report['executed']:
                suffix = (' (state %d, result 0x%08X)' % (observed['state'], observed['last_result'] & 0xffffffff)
                          if observed else '')
                raise ScheduleError('No confirmed interactive smoke child execution before timeout' + suffix + '.')
        except Exception as error:
            failure = error
            raise
        finally:
            try:
                try:
                    snapshot = scheduler.read(instances=True)
                    if snapshot is not None and snapshot['running']:
                        scheduler._call('stop-smoke', previous=scheduler._owned(snapshot))
                finally:
                    scheduler.remove()
                    report['removed'] = True
            except Exception as cleanup:
                detail = ('; ' + smoke_error(failure)) if failure is not None else ''
                raise ScheduleError('Smoke cleanup failed: ' + smoke_error(cleanup) + detail) from cleanup
