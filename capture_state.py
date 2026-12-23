"""Read WASAPI session state per process. Does not capture any audio."""
import ctypes as c
from contextlib import contextmanager
from uuid import UUID

P=c.c_void_p
D=c.c_uint32
ole=c.WinDLL('ole32')


def guid(value):
    return (c.c_ubyte*16).from_buffer_copy(UUID(value).bytes_le)


def call(obj,method,signature,*args):
    table=c.cast(obj,c.POINTER(c.POINTER(P)))[0]
    status=c.WINFUNCTYPE(c.c_long,P,*signature)(table[method])(obj,*args)
    if status<0:
        raise OSError(status)
    return status


@contextmanager
def interface(obj,method=None,signature=(),args=()):
    pointer=P()
    if method is None:
        hr=ole.CoCreateInstance(guid("bcde0395-e52f-467c-8e3d-c4579291692e"),None,1,
                                guid("a95664d2-9614-4f35-a746-de8db63617e6"),c.byref(pointer))
        if hr<0:
            raise OSError(hr)
    else:
        call(obj,method,(*signature,P),*args,c.byref(pointer))
    if not pointer.value:
        raise OSError('No interface')
    try:
        yield pointer
    finally:
        call(pointer,2,())


def count(collection):
    n=D()
    call(collection,3,(P,),c.byref(n))
    return n.value


def endpoint_active(device,pid):
    manager=guid("77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f")
    control2=guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
    with interface(device,3,(P,D,P),(manager,23,None)) as mgr, interface(mgr,5) as sessions:
        for i in range(count(sessions)):
            with interface(sessions,4,(D,),(i,)) as ctrl:
                state=D()
                call(ctrl,3,(P,),c.byref(state))
                if state.value!=1:
                    continue
                with interface(ctrl,0,(P,),(control2,)) as extended:
                    owner=D()
                    if call(extended,14,(P,),c.byref(owner))==0 and owner.value==pid:
                        return True
    return False


def recording(pid):
    hr=ole.CoInitializeEx(None,0)
    if hr<0 and hr!=-2147417850:
        return None
    result=False
    try:
        with interface(None) as root, interface(root,3,(D,D),(1,1)) as devices:
            for i in range(count(devices)):
                try:
                    with interface(devices,4,(D,),(i,)) as device:
                        if endpoint_active(device,pid):
                            return True
                except OSError:
                    result=None
    except OSError:
        return None
    finally:
        if hr>=0:
            ole.CoUninitialize()
    return result
