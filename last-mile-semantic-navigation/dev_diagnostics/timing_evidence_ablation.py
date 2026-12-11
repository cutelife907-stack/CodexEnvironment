"""Fixed-penalty timing-evidence ablation on the public development subset."""

import json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collections import defaultdict
from itertools import product
from hashlib import sha256
from fractions import Fraction
from time import perf_counter
from map_families import family_key, raw_geometry_support
from simulator import MASKS,BITS,Problem,DELAYS_IN,DELAYS_OUT,DELAY_SUPPORT,REPLIES,REPLY_WEIGHTS, require_baseline_query_model

ID='EXP-20261212-001:PILOT-DEVELOPMENT-v1'
G=defaultdict(list)
for edges in raw_geometry_support(): G[family_key(edges)].append(edges)
families=sorted(G,key=lambda k:sha256(repr((ID,k)).encode()).digest())[:32]
edges=tuple(e for k in families for e in G[k])
assert len(families)==32 and len(edges)==62
TARGETS=("A","B")
EPS=1e-12
SCALE=100_000_000
wrong_penalty, inquiry_cost, wait_cost=2.,.16,.08
BASELINE_NUMERATORS = {
    1.: {
        False: (22910790000, 2204580000, 18362250000, 26420650000, 25115370000),
        True: (23211870000, 2586390000, 18021000000, 25891900000, 25798260000),
    },
    .5: {
        False: (22625249375, 2239644375, 18192000000, 26175900000, 24864893750),
        True: (23100140000, 2581110000, 18021000000, 25916700000, 25681250000),
    },
    0.: dict.fromkeys((False, True),
        (22988410000, 2575830000, 18021000000, 25941500000, 25564240000)),
}

def posterior(b,l):
 row=tuple(p*q for p,q in zip(b,l))
 mass=sum(row)
 return mass,tuple(q/mass for q in row) if mass else ()
def delivery_prob(b,x):
 return sum(p for p,m in zip(b,MASKS) if m & BITS[x])
def law(p,rho):
 require_baseline_query_model(p)
 marginal=(.50,.20,.125,.175) if p.completeness=="missing" else DELAYS_IN
 true=tuple(tuple(rho*a+(1-rho)*b for a,b in zip(DELAYS_IN if m else DELAYS_OUT,marginal))
            for m in MASKS)
 return true,tuple(marginal for m in MASKS)
def observations(delays,limit):
 for d in range(1,limit+1):
  for j,reply in enumerate(REPLIES):
   yield d,reply,tuple(row[d-1] for row in delays),tuple(row[j] for row in REPLY_WEIGHTS)
 yield limit,None,tuple(sum(x for dt,x in zip(DELAY_SUPPORT,row) if dt is None or dt>limit)
                        for row in delays),(1.,)*len(MASKS)
def plan(p,pos,t,b,can_scan,can_ask,delays):
 require_baseline_query_model(p)
 best,value="abandon",0.
 if t>=p.deadline:return None,0.
 def consider(action,v):
  nonlocal best,value
  if v>value+EPS:best,value=action,v
 for x in TARGETS:
  if t+p.distance(pos,x)+1<=p.deadline:
   fit=delivery_prob(b,x)
   consider("deliver"+x,fit-wrong_penalty*(1-fit))
 if can_scan:
  for x in TARGETS:
   when=t+p.distance(pos,x)+1
   if when+1>p.deadline:continue
   expectation=0.
   for supported in (True,False):
    m,next_b=posterior(b,p.scan_likelihood(x,supported))
    if m:expectation+=m*plan(p,x,when,next_b,False,can_ask,delays)[1]
   consider("scan"+x,expectation)
 if can_ask and t+2+min(p.distance(pos,x) for x in TARGETS)<=p.deadline:
  expectation=-inquiry_cost
  for ticks,reply,timing,content in observations(delays,min(2,p.deadline-t)):
   m,next_b=posterior(b,tuple(x*y for x,y in zip(timing,content)))
   if m:
    expectation+=m*(plan(p,pos,t+ticks,next_b,can_scan,False,delays)[1]-wait_cost*ticks)
  consider("ask",expectation)
 return best,value

def simulate(p,masked,rho,check_actions):
 actual,blind=law(p,rho)
 assumed=blind if masked else actual
 totals=[0]*5
 trace=[]
 paired_states=0
 def reweight(g,likelihood,degree):
  n=[w*q for w,q in zip(g,likelihood)]
  assert all(q%degree==0 for q in n),n
  return tuple(q//degree for q in n)
 def visit(pos,t,b,g,can_scan,can_ask,path):
  nonlocal paired_states
  mass=sum(g)
  if not mass:return
  action,value=plan(p,pos,t,b,can_scan,can_ask,assumed)
  if check_actions:
   decision_a,v_a=plan(p,pos,t,b,can_scan,can_ask,actual)
   decision_b,v_b=plan(p,pos,t,b,can_scan,can_ask,blind)
   # For complete maps X retains zero posterior under either model.
   assert decision_a==decision_b and abs(v_a-v_b)<1e-10,(p,path,decision_a,decision_b,v_a,v_b)
   paired_states+=1
  trace.append((path,action,mass))
  if action in (None,"abandon"):return
  if action.startswith("deliver"):
   x=action[-1]
   assert t+p.distance(pos,x)+1<=p.deadline
   k=sum(w for w,m in zip(g,MASKS) if m&BITS[x])
   totals[0]+=k;totals[1]+=mass-k;totals[4]+=mass
  if action.startswith("scan"):
   x=action[-1]
   when=t+p.distance(pos,x)+1
   children=[]
   for seen in (True,False):
    l=p.scan_likelihood(x,seen)
    w,next_b=posterior(b,l)
    ng=reweight(g,tuple(round(q*100) for q in l),100)
    if not sum(ng):continue
    assert w>0
    children.append(sum(ng))
    visit(x,when,next_b,ng,False,can_ask,(*path,(action,seen)))
   assert sum(children)==mass
  if action=="ask":
   assert can_ask
   limit=min(2,p.deadline-t)
   totals[2]+=mass
   children=[]
   for real,target in zip(observations(actual,limit),observations(assumed,limit)):
    d,r,real_timing,content=real
    d2,r2,model_timing,target_content=target
    assert (d,r,content)==(d2,r2,target_content)
    # All *observable* durations and survival through tick 1/2 have
    # two decimal digits at rho in {0, .5, 1}, even if d=3/P∞ does not.
    assert all(abs(x*100-round(x*100))<1e-10 for x in real_timing)
    ng=reweight(g,tuple(round(x*100)*round(y*100) for x,y in zip(real_timing,content)),10000)
    if not sum(ng):continue
    children.append(sum(ng));totals[3]+=d*sum(ng)
    # For the timing-masked action choose using content only; model_timing
    # cancels in normalization (joint planning uses it for branch weight).
    l=content if masked else tuple(x*y for x,y in zip(model_timing,content))
    w,next_b=posterior(b,l)
    assert w>0
    visit(pos,t+d,next_b,ng,can_scan,False,(*path,(action,d,r)))
   assert sum(children)==mass
 visit("S",0,p.prior,tuple(round(p0*SCALE) for p0 in p.prior),True,True,())
 assert totals[4]==totals[0]+totals[1]
 return totals,trace,paired_states

def negative_fixtures():
 p=Problem((2,5,3),"missing","high",6)
 full,blind=law(p,1.)
 f={ (d,r):posterior(p.prior,tuple(x*y for x,y in zip(time,reply)))[1]
     for d,r,time,reply in observations(full,2)}
 m={ (d,r):posterior(p.prior,reply)[1] for d,r,time,reply in observations(blind,2)}
 values=(f[2,None][-1],m[2,None][-1],delivery_prob(f[2,None],"A"),delivery_prob(m[2,None],"A"),
         delivery_prob(posterior(f[2,None],p.scan_likelihood("A",True))[1],"A"),
         delivery_prob(posterior(m[2,None],p.scan_likelihood("A",True))[1],"A"),
         delivery_prob(f[1,"A"],"A"),delivery_prob(m[1,"A"],"A"),
         delivery_prob(f[2,"A"],"A"),delivery_prob(m[2,"A"],"A"))
 expected=(.5,.25,.3,.45,.0585/.111,.2925/.43,.2055/.2195,.0685/.0765,.0685/.0765,.0685/.0765)
 assert all(abs(a-b)<1e-10 for a,b in zip(values,expected)), values
 print("audit fixture verified (forced, not policy-selected):",values,flush=True)

def campaign(rho):
 rows={False:[],True:[]}
 different_roots=0
 different_on_policy=0
 n_same=0
 for e,complete,noise,offset in product(edges,("complete","missing"),("low","high"),(1,4)):
  dummy=Problem(e,complete,noise,1)
  p=Problem(e,complete,noise,max(dummy.distance("S","A"),dummy.distance("S","B"))+offset)
  check=not rho or complete=="complete"
  full,tf,sf=simulate(p,False,rho,check)
  mask,tm,sm=simulate(p,True,rho,check)
  if check:
   assert tf==tm and full==mask
   n_same+=sf
  different_roots+=(tf[0][1]!=tm[0][1])
  different_on_policy+=(tf!=tm)
  for method,result in ((False,full),(True,mask)):
   rows[method].append(dict(edges=p.edges,completeness=complete,noise=noise,T=p.deadline,numerators=result))
 d=(len(edges)*8)*SCALE
 metrics=[]
 for method in (False,True):
  total=tuple(map(sum,zip(*(row["numerators"] for row in rows[method]))))
  assert total==BASELINE_NUMERATORS[rho][method],(rho,method,total)
  a=tuple(Fraction(x,d) for x in total)
  checks=(a[1]<=Fraction(7,100),a[2]<=Fraction(45,100),a[3]<=Fraction(67,100),a[4]>=Fraction(1,2))
  metrics.append(a)
  print("rho",rho,"masked",method,"numerators",total,"denominator",d,"values",[float(x) for x in a],
        "wrong/query/wait/coverage passed?",checks,"overall",all(checks),flush=True)
 print("rho",rho,"different roots",different_roots,"different reachable histories",different_on_policy,
       "equal-state checks",n_same,"full minus masked",[float(a-b) for a,b in zip(*metrics)],flush=True)
 return rows


if __name__=="__main__":
 negative_fixtures()
 start=perf_counter()
 all_rows={rho:campaign(rho) for rho in (1.,0.,.5)}
 print("wall time",perf_counter()-start,flush=True)
 if os.getenv("CERTIFICATE_FILE"):
  with open(os.environ["CERTIFICATE_FILE"],"w",encoding="utf8") as f:
   json.dump(dict(scope=ID,rho_cases=[1.,0.,.5],budgets=[.07,.45,.67,.5],penalties=[2,.16,.08],
             case_denominator=SCALE,metrics=["correct","wrong","inquiry","wait","coverage"],rows=all_rows),f)
