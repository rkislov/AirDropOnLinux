"""One BlueZ SDP lookup for a bonded phone. Run in a short-lived helper."""
from ctypes import (CDLL, Structure, POINTER, byref, c_int, c_uint32,
                    c_void_p, create_string_buffer)
import sys
import uuid


class Node(Structure):
    pass


List = POINTER(Node)
Node._fields_ = [('next', List), ('data', c_void_p)]


def lookup(address, service):
    lib = CDLL('libbluetooth.so.3')

    def fn(name, result, *args):
        f = getattr(lib, name)
        f.restype, f.argtypes = result, args
        return f

    append = fn('sdp_list_append', List, List, c_void_p)
    connect = fn('sdp_connect', c_void_p, c_void_p, c_void_p, c_uint32)
    close = fn('sdp_close', c_int, c_void_p)
    create = fn('sdp_uuid128_create', c_void_p, c_void_p, c_void_p)
    search = fn('sdp_service_search_attr_req', c_int, c_void_p, List, c_int, List, POINTER(List))
    protocols = fn('sdp_get_access_protos', c_int, c_void_p, POINTER(List))
    port = fn('sdp_get_proto_port', c_int, List, c_int)
    remote = bytes.fromhex(address.replace(':', ''))[::-1]
    if len(remote) != 6:
        raise ValueError()
    token = (c_uint32 * 8)()
    create(token, uuid.UUID(service).bytes)
    session = connect(create_string_buffer(6), remote, 0)
    if not session:
        return None
    try:
        # SDP_ATTR_REQ_RANGE over all attributes, scoped to this service UUID.
        attrs = c_uint32(0xffff)
        records, access = List(), List()
        if search(session, append(None, token), 2, append(None, byref(attrs)), byref(records)):
            return None
        found = set()
        while records:
            if not protocols(records.contents.data, byref(access)):
                channel = port(access, 3)  # RFCOMM UUID
                if channel in range(1, 31):
                    found.add(channel)
            records = records.contents.next
        return found.pop() if len(found) == 1 else None
    finally:
        close(session)


if __name__ == '__main__':
    print(lookup(*sys.argv[1:]) or '')
