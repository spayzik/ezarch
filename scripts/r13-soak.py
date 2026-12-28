"""Loopback-only smoke/soak with explicit synthetic organization and bounded workload."""
import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
import httpx

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base')
    parser.add_argument('pid',type=int)
    parser.add_argument('out',type=Path)
    parser.add_argument('--seconds',type=int,default=480)
    args=parser.parse_args()
    base=urlsplit(args.base)
    assert base.hostname=="127.0.0.1" and base.scheme=="http" and base.port and not base.username and not base.password
    assert 60<=args.seconds<=3600
    proc=Path('/proc')/str(args.pid)
    assert b'apps.api.worker' in (proc/'cmdline').read_bytes().split(b'\0')
    with httpx.Client(base_url=args.base,timeout=10,trust_env=False) as client:
        assert client.get('/auth/session').json()=={'demo':True}
        client.headers.update({'X-Demo':'analyst'})
        assert client.get('/api/v1/state').json()['org']['dataset']=='enterprise'
        start=time.monotonic()
        data=[]
        while time.monotonic()-start<args.seconds:
            t=time.monotonic()
            key=f'soak-{time.time_ns()}'
            def send():
                return client.post('/api/v1/assistant',json={'query':'ERP','tool':'search_catalog','routing':'local'},headers={'Idempotency-Key':key}).raise_for_status().json()['id']
            job=send()
            assert job==send()
            while time.monotonic()-t<15:
                result=client.get('/api/v1/jobs/'+str(job)).raise_for_status().json()
                if result['status']=='done':
                    assert result['result']['facts'] and result['result']['routing']=='explicit'
                    break
                assert result['status'] in {'running','queued','retry'}
                time.sleep(.2)
            else:raise TimeoutError("queue stalled")
            mem=next(int(line.split()[1]) for line in (proc/'status').read_text().splitlines() if line.startswith('VmRSS:'))
            data.append({'at':round(time.monotonic()-start,2),'latency':round(time.monotonic()-t,3),'rss_kib':mem})
            args.out.write_text(json.dumps(data))
            time.sleep(max(0,4-(time.monotonic()-t)))
if __name__=="__main__":
    main()
