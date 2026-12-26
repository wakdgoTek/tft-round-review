"""Administrator-only quota check. No game data, client IDs or user metadata."""
import hashlib
import hmac
import http.client
import json
import sys

from insights_service import dashboard


def read_capacity():
    client=http.client.HTTPSConnection('hexnote-vault.hexnote.workers.dev',timeout=10)
    try:
        client.request('GET','/capacity',headers={'Authorization':'Bearer '+reader(),
                                                'User-Agent':'HexNoteAdmin/1.0'})
        response=client.getresponse()
        if response.status!=200:
            raise RuntimeError('capacity: HTTP '+str(response.status))
        data=json.loads(response.read(1024))
        return {k:int(data[k]) for k in ('day','used','limit','retained','bytes','samples','tested','agree')}
    finally:
        client.close()


def reader():
    return hmac.new(dashboard.dpapi(dashboard.KEY.read_bytes(),False),
                    b'hexnote-capacity-v1',hashlib.sha256).hexdigest()


if __name__=='__main__':
    if sys.argv[1:]==['--verifier'] and not sys.stdout.isatty():
        sys.stdout.write(hashlib.sha256(reader().encode()).hexdigest())
    elif not sys.argv[1:]:
        print(read_capacity())
