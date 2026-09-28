#!/usr/bin/env python3
import argparse, hashlib, time
p=argparse.ArgumentParser(); p.add_argument("--mb",type=int,default=384); p.add_argument("--seconds",type=int,default=10); a=p.parse_args()
buf=bytearray(a.mb*1024*1024)
for i in range(0,len(buf),4096): buf[i]=(i//4096)%251
end=time.time()+a.seconds; rounds=0; h=hashlib.sha256(); chunk=memoryview(buf)[:8*1024*1024]
while time.time()<end: h.update(chunk); rounds+=1
print("WORKLOAD_OK",a.mb,a.seconds,rounds,h.hexdigest()[:16])
