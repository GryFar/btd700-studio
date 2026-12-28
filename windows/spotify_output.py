"""Per-application playback preference for Spotify on Windows 10/11.

Read-only by default. The two explicit destinations use only the render
console and multimedia roles and never change any volume or system default.
AudioPolicyConfig is an internal API. ABI reference: File-New-Project/EarTrumpet,
Interop/MMDeviceAPI/IAudioPolicyConfigFactoryVariantFor{21H2,Downlevel}.cs.
"""
import ctypes as c
import os
import sys
from contextlib import contextmanager

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coreaudio as ca
from coreaudio import P, U, I, ptr, by

PREFIX = r'\\?\SWD#MMDEVAPI#'
RENDER = '#{e6327cad-dcec-4949-ae8a-991e976a79d2}'
ROLES = (1, 0)  # eMultimedia, eConsole
FACTORIES = ('ab3d4648-e242-459f-b02f-541c70306324',
             '2a59116d-6c4f-45e0-a74f-707e3fef9258')


class RouteError(Exception):
    pass


def require(hr):
    if hr < 0:
        raise RouteError('HRESULT_%08X' % (hr & 0xffffffff))


def setup():
    cb = c.WinDLL('combase.dll')
    for name, args, out in [
        ('RoInitialize', [U], I), ('RoUninitialize', [], None),
        ('WindowsCreateString', [c.c_wchar_p, U, ptr(P)], I),
        ('WindowsDeleteString', [P], I),
        ('WindowsGetStringRawBuffer', [P, ptr(U)], P),
        ('RoGetActivationFactory', [P, P, ptr(P)], I),
    ]:
        fn = getattr(cb, name)
        fn.argtypes, fn.restype = args, out
    return cb


@contextmanager
def hstring(cb, value):
    ref = P()
    if value:
        require(cb.WindowsCreateString(value, len(value.encode('utf-16le')) // 2, by(ref)))
    try:
        yield ref
    finally:
        if ref:
            cb.WindowsDeleteString(ref)


@contextmanager
def policy():
    cb = setup()
    require(cb.RoInitialize(1))
    factory = P()
    try:
        with hstring(cb, 'Windows.Media.Internal.AudioPolicyConfig') as cls:
            for iid in FACTORIES:
                factory = P()
                hr = cb.RoGetActivationFactory(cls, ca.guid(iid), by(factory))
                if hr >= 0 and factory:
                    break
            else:
                raise RouteError('UNSUPPORTED')
        yield Policy(cb, factory)
    finally:
        ca.release(factory)
        cb.RoUninitialize()


class Policy:
    def __init__(self, cb, factory):
        self.cb = cb
        self.obj = factory

    def method(self, idx, final):
        table = c.cast(self.obj, ptr(ptr(P)))[0]
        return c.WINFUNCTYPE(I, P, U, I, I, final)(table[idx])

    def get(self, pid, role):
        if role not in ROLES:
            raise RouteError('ROLE')
        result = P()
        try:
            hr = self.method(26, ptr(P))(self.obj, pid, 0, role, by(result))
            require(hr)
            if not result:
                return ''
            size = U()
            data = self.cb.WindowsGetStringRawBuffer(result, by(size))
            return c.wstring_at(data, size.value) if data else ''
        finally:
            if result:
                self.cb.WindowsDeleteString(result)

    def set(self, pid, role, value):
        if role not in ROLES:
            raise RouteError('ROLE')
        with hstring(self.cb, value) as h:
            require(self.method(25, P)(self.obj, pid, 0, role, h))


def session_pids(ep):
    """Get the owning PID of render sessions, including paused ones."""
    mgr = ca.api(ep,'77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f')
    collection = P()
    try:
        ca.invoke(mgr,5,[ptr(P)],by(collection))
        n = I()
        ca.invoke(collection,3,[ptr(I)],by(n))
        for i in range(n.value):
            ses, control = P(), P()
            try:
                ca.invoke(collection,4,[I,ptr(P)],i,by(ses))
                state = I()
                ca.invoke(ses,3,[ptr(I)],by(state))
                if state.value not in (0,1):
                    continue
                ca.invoke(ses,0,[P,ptr(P)],ca.guid('bfb7ff88-7239-4fc9-8fa2-07c950be9c6d'),by(control))
                pid = U()
                ca.invoke(control,14,[ptr(U)],by(pid))
                if pid.value:
                    yield pid.value, state.value
            except OSError:
                continue
            finally:
                ca.release(control)
                ca.release(ses)
    finally:
        ca.release(collection)
        ca.release(mgr)


def find_spotify(eps):
    import psutil
    found = {}
    for ep in eps:
        try:
            for pid, active in session_pids(ep):
                try:
                    proc = psutil.Process(pid)
                    if proc.name().casefold() == 'spotify.exe':
                        found[pid] = (max(active, found.get(pid, (-1,))[0]), proc)
                except psutil.Error:
                    pass
        except OSError:
            continue
    if found:
        candidates = [p for flag,p in found.values() if flag] or [p for flag,p in found.values()]
        if len(candidates) != 1:
            raise RouteError('AMBIGUOUS_SPOTIFY')
        return candidates[0]
    # No WASAPI session left after pausing. Limit fallback to the installed
    # desktop Spotify app root, excluding Chromium renderer subprocesses.
    roots = []
    for proc in psutil.process_iter(['name']):
        if (proc.info.get('name') or '').casefold() != 'spotify.exe':
            continue
        try:
            exe = os.path.normcase(proc.exe())
            parent = proc.parent()
            if parent and parent.name().casefold() == 'spotify.exe':
                continue
            directory = os.path.dirname(exe)
            pkg = os.path.basename(directory)
            store = os.path.normcase(os.path.join(os.environ['ProgramFiles'],'WindowsApps'))
            roaming = os.path.normcase(os.path.join(os.environ['APPDATA'],'Spotify'))
            if os.path.basename(exe) == 'spotify.exe' and (directory == roaming or
                    (os.path.dirname(directory) == store and pkg.startswith('spotifyab.spotifymusic_')
                     and pkg.endswith('_zpdnekdrzrea0'))):
                roots.append(proc)
        except (psutil.Error, KeyError):
            continue
    if len(roots) != 1:
        raise RouteError('NO_SPOTIFY' if not roots else 'AMBIGUOUS_SPOTIFY')
    return roots[0]


def targets(eps):
    devices = {'DIRECT': [], 'SONAR': []}
    for ep in eps:
        try:
            ident = ca.getid(ep)
            device, label = ca.name(ident)
            if device == 'BTD 700':
                key = 'DIRECT'
            elif (device.casefold() == 'steelseries sonar virtual audio device' and
                  label.casefold() == 'steelseries sonar - media'):
                key = 'SONAR'
            else:
                continue
            devices[key].append(PREFIX + ident + RENDER)
        except OSError:
            pass
    return devices


def classify(value, devices):
    if not value:
        return 'DEFAULT'
    for key, items in devices.items():
        if any(value.casefold() == x.casefold() for x in items):
            return key
    return 'OTHER'


def ensure_spotify(proc):
    if not proc.is_running() or proc.name().casefold() != 'spotify.exe':
        raise RouteError('SPOTIFY_EXITED')


def apply(policy, proc, devices, mode):
    ensure_spotify(proc)
    old = {role: policy.get(proc.pid, role) for role in ROLES}
    if mode == 'STATUS':
        a, b = (classify(old[r], devices) for r in ROLES)
        return a if a == b else 'MIXED MEDIA_' + a + ' CONSOLE_' + b
    if mode not in ('DIRECT','SONAR'):
        raise RouteError('MODE')
    options = devices[mode]
    if len(options) != 1:
        raise RouteError(('MISSING_' if not options else 'AMBIGUOUS_') + mode)
    target = options[0]
    if all(value.casefold() == target.casefold() for value in old.values()):
        return mode
    try:
        for r in ROLES:
            ensure_spotify(proc)
            policy.set(proc.pid, r, target)
        for r in ROLES:
            ensure_spotify(proc)
            if policy.get(proc.pid, r).casefold() != target.casefold():
                raise RouteError('VERIFY')
    except Exception as e:
        failed = False
        for r in reversed(ROLES):
            try:
                ensure_spotify(proc)
                if policy.get(proc.pid, r).casefold()!=old[r].casefold():
                    policy.set(proc.pid, r, old[r])
            except Exception:
                failed = True
        for r in ROLES:
            try:
                ensure_spotify(proc)
                if policy.get(proc.pid, r).casefold() != old[r].casefold():
                    failed = True
            except Exception:
                failed = True
        if failed:
            raise RouteError('ROLLBACK_FAILED') from e
        raise RouteError('RESTORED_' + (str(e) if isinstance(e,RouteError) else 'FAILED')) from e
    return mode


def main(args):
    modes = {'--direct': 'DIRECT','--sonar': 'SONAR','--status': 'STATUS'}
    if len(args) > 1 or (args and args[0] not in modes):
        print('ERROR ARGUMENT')
        return 2
    try:
        with ca.endpoints() as (_, eps):
            proc = find_spotify(eps)
            devices = targets(eps)
            with policy() as factory:
                result = apply(factory, proc, devices, modes[args[0]] if args else 'STATUS')
        print('OK ' + result)
        return 0
    except RouteError as e:
        print('ERROR ' + str(e))
    except ImportError:
        print('ERROR DEPENDENCY')
    except Exception:
        print('ERROR WINDOWS')
    return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
