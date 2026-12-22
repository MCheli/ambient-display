"""Run ambient-display's own server with made-up data (no real sources), for layout tests."""
import sys, os, math, random, time, datetime as dt, threading
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import server as s
import ambient_state as st, pathlib
st.use_dir(pathlib.Path(__import__("tempfile").mkdtemp()))
random.seed(4)
T=lambda: time.time()
def cal(o):
    t=s.today(); D=lambda n,h=None: (t+dt.timedelta(days=n)).isoformat()+(f"T{h}:00-05:00" if h else "")
    E=[(0,"18:30","Sample: dinner with friends",None),(1,None,"Sample: trash and recycling",None),(3,None,"Christmas Day","holiday"),(5,"09:00","Sample: dentist",None),(8,None,"Sample Person","birthday"),(10,None,"New Year's Day","holiday"),(13,"14:00","Sample: furnace service",None),(20,None,"Sample Couple · 10 yr","anniversary"),(24,"19:00","Sample: concert",None),(27,None,"Martin Luther King Jr. Day","holiday")]
    return {"events":[{"start":D(n,h),"title":x,"allDay":h is None,"kind":k} for n,h,x,k in E],"notes":{}}
def hist(o):
    n=145; t1=T(); t0=t1-86400; ser=[]
    for i,c in enumerate(o["series"]):
        base=[34,58,68,66,70,69,71][i%7]; v=[round(base+(6 if i==0 else 2)*math.sin(k/23+i)+random.random(),1) for k in range(n)]
        ser.append({"label":c["label"],"entity":c["entity"],"values":v,"now":v[-1],"min":min(v),"max":max(v)})
    return {"start":t0,"bucketSeconds":600,"end":t1,"series":ser,"nights":[[t1-70000,t1-25000]],"unit":"°F"}
def tl(o):
    t1=T(); t0=t1-43200; gs=[]
    for g in o["groups"]:
        rows=[]
        for r in g["rows"]:
            if r.get("kind")=="location": sp=[[t0,t0+20000,"home"],[t0+20000,t0+30000,"not_home"],[t0+30000,t1,"home"]]
            else:
                sp=[];a=t0;on=False
                while a<t1:
                    b=min(t1,a+random.uniform(300,6000 if not on else 2000)); sp.append([a,b,"on" if on else "off"]);a=b;on=not on
            rows.append({"label":r["label"],"entity":r["entity"],"kind":r.get("kind"),"spans":sp,"state":sp[-1][2],"events":len(sp)//2,"activeMinutes":44})
        gs.append({"label":g["label"],"rows":rows})
    return {"start":t0,"end":t1,"groups":gs,"nights":[[t1-9000,t1]]}
def money(o):
    d=s.today(); a=[];x=0
    for i in range(d.day): x+=random.uniform(10,120); a.append(round(x,2))
    b=[];y=0
    for i in range(30): y+=random.uniform(10,120); b.append(round(y,2))
    return {"pace":{"month":d.strftime("%Y-%m"),"last_month":"2026-11","days_in_month":31,"this_month":a,"last_month_series":b,"this_total":a[-1],"same_day_last_month":b[d.day-1],"last_month_total":b[-1]},
     "week":{"week_start":"2026-12-13","week_end":"2026-12-19","complete":True,"spending":420,"prior_weekly_avg":510,"transaction_count":23,"uncategorized":0,"categories":[{"category":"Sample "+c,"total":t,"prior_avg":p} for c,t,p in (("groceries",140,150),("gas",60,55),("dining",90,120),("home",80,60))],"largest":[{"date":"2026-12-15","merchant":"Sample store","category":"Sample home","amount":80.12},{"date":"2026-12-16","merchant":"Sample grocer","category":"Sample groceries","amount":74.5}],"upcoming_bills":[]}}
def srv(o):
    t=int(T()); S=lambda b:[[t-10800+60*i,round(b*(1+.4*math.sin(i/9)+random.random()*.2),2)] for i in range(180)]
    return {"at":t,"stale":False,"failed":0,"cpu":14.2,"mem":43.1,"memTotal":270e9,"cores":56,"netIn":2.1e6,"netOut":9e5,"containers":88,"uptime":1.1e6,"targetsUp":14,"targetsDown":0,"load":[5.1,4.8,4.6],"disks":[{"mount":m,"label":l,"sizeBytes":z,"usedPct":p} for m,l,z,p in (("/","System",2e11,44),("/data","Data",2e12,31),("/storage","Storage",4e12,58),("/mnt/nas","NAS",2e13,40))],"topCpu":[{"name":f"sample-{i}","value":20-3*i} for i in range(5)],"topMem":[{"name":f"sample-{i}","value":(9-i)*1e9} for i in range(5)],"series":{"netIn":S(2e6),"netOut":S(9e5),"load1":S(5),"load5":S(5),"load15":S(4.8)}}
otd=lambda o:{"month":12,"day":22,"events":[{"year":1808,"text":"Ludwig van Beethoven conducts and performs in concert at the Theater an der Wien, Vienna, with the premiere of his Fifth Symphony.","title":"Beethoven concert of 22 December 1808","description":"Benefit concert in Vienna","extract":"The concert was a benefit concert held for Beethoven at the Theater an der Wien in Vienna that featured the public premieres of the Fifth and Sixth Symphonies, the Fourth Piano Concerto and the Choral Fantasy. Sample extract text for layout.","image":None,"related":[]}]}
for k,f in {"calendar":cal,"ha_history":hist,"ha_timeline":tl,"money":money,"server":srv,"onthisday":otd,"quote":lambda o:{"quote":"The impediment to action advances action. What stands in the way becomes the way.","author":"Marcus Aurelius","source":"local"},"tasks":s.fixture_tasks}.items(): s.SOURCES[k]=(f,30)
s.REQUIRES={}; s.SOURCES["knowledge"]=(lambda o:{"url":"about:blank"},3600)
if __name__=="__main__": s.Server(("127.0.0.1",s.PORT),s.Handler).serve_forever()
