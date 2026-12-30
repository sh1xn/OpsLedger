"""Process-local request limits for the public demo; not a distributed firewall."""
from collections import deque
from threading import Lock
import time
from starlette.responses import JSONResponse


class WindowBudget:
    def __init__(self,limit,seconds=60,max_keys=2048):
        self.limit=limit; self.seconds=seconds; self.max_keys=max_keys
        self.buckets={}; self.lock=Lock()

    def reserve(self,key='all'):
        if not self.limit: return True
        now=time.monotonic(); cutoff=now-self.seconds
        with self.lock:
            for k,q in list(self.buckets.items()):
                if not q or q[-1]<=cutoff: self.buckets.pop(k,None)
            if key not in self.buckets and len(self.buckets)>=self.max_keys: return False
            q=self.buckets.setdefault(key,deque())
            while q and q[0]<=cutoff: q.popleft()
            if len(q)>=self.limit: return False
            q.append(now); return True


class PublicBoundary:
    """Cap mutating request size and global admission before DB/LLM work.

    Reads are not globally throttled here. TLS, network abuse and distributed
    traffic limits belong at the host/gateway. No forwarded-IP trust assumption.
    """
    def __init__(self,app,rpm=180,max_body=32768):
        self.app=app; self.gate=WindowBudget(rpm); self.max_body=max_body

    async def __call__(self,scope,receive,send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        async def secure_send(message):
            if message['type']=='http.response.start':
                headers=message.setdefault('headers',[])
                headers.append((b'x-content-type-options',b'nosniff'))
                headers.append((b'x-frame-options',b'DENY'))
                headers.append((b'referrer-policy',b'no-referrer'))
                if scope['path'].startswith('/api/') or scope['path']=='/health': headers.append((b'cache-control',b'no-store'))
            await send(message)
        if scope['method'] not in ('POST','PUT','PATCH','DELETE'):
            return await self.app(scope,receive,secure_send)
        if not self.gate.reserve():
            return await JSONResponse({'detail':'Demo is busy. Try again shortly.'},status_code=429,headers={'Retry-After':'60'})(scope,receive,secure_send)
        # Buffer only up to the cap, including chunked requests without Content-Length.
        body=bytearray()
        while True:
            item=await receive()
            if item['type']=='http.disconnect': return
            chunk=item.get('body',b'')
            if len(body)+len(chunk)>self.max_body:
                return await JSONResponse({'detail':'Request too large.'},status_code=413)(scope,receive,secure_send)
            body.extend(chunk)
            if not item.get('more_body',False): break
        sent=False
        async def buffered():
            nonlocal sent
            if not sent:
                sent=True; return {'type':'http.request','body':bytes(body),'more_body':False}
            return await receive()
        return await self.app(scope,buffered,secure_send)
