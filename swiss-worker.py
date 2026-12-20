"""Offline native Swiss Ephemeris worker: one JSON query per line on stdin, one JSON answer per line on stdout. No network and no fallback."""
import ctypes as c,datetime,hashlib,json,math,os,pathlib,sys
import erfa,numpy as np
base=pathlib.Path(__file__).parent;root=pathlib.Path(sys.argv[1]).resolve()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
manifest=json.loads((base/'swiss-manifest.json').read_text())
mode=sys.argv[2] if len(sys.argv)>2 else 'geometric'
if mode not in ['geometric','apparent','sky']:sys.exit(1)
profile=json.loads((base/{'geometric':'swiss-profile.json','apparent':'swiss-apparent-profile.json','sky':'swiss-sky-profile.json'}[mode]).read_text())
manifest_digest=digest(manifest);profile_digest=digest(profile)
checks=list(manifest['files'])
def verify_files():
    for item in checks:
        b=(root/item['path']).read_bytes()
        if len(b)!=item['bytes'] or hashlib.sha256(b).hexdigest()!=item['sha256']:raise ValueError('SWISS_FILES_CHANGED')
try:
    if erfa.__version__!='2.0.1.5' or np.__version__!='2.2.6':raise ValueError('RUNTIME_VERSION_MISMATCH')
    if profile['source_manifest_digest']!=manifest_digest:raise ValueError('SWISS_PROFILE_MISMATCH')
    receipt=json.loads((root/'runtime-build.json').read_text())
    if set(receipt)!={'schema','manifest_digest','library_name','library_bytes','library_sha256'} or receipt['schema']!='qualion.swiss.local-build.v1' or receipt['manifest_digest']!=manifest_digest or receipt['library_name'] not in ('libswe.so','libswe.dylib'):raise ValueError('SWISS_BUILD_MISMATCH')
    checks.append({'path':receipt['library_name'],'bytes':receipt['library_bytes'],'sha256':receipt['library_sha256']})
    verify_files()
    # Upstream permits an environment override; never inherit it into this profile.
    os.environ.pop('SE_EPHE_PATH',None)
    lib=c.CDLL(str(root/receipt['library_name']))
    lib.swe_version.argtypes=[c.c_char_p];lib.swe_version.restype=c.c_char_p
    lib.swe_set_ephe_path.argtypes=[c.c_char_p]
    lib.swe_calc.argtypes=[c.c_double,c.c_int,c.c_int,c.POINTER(c.c_double),c.c_char_p];lib.swe_calc.restype=c.c_int
    lib.swe_utc_to_jd.argtypes=[c.c_int,c.c_int,c.c_int,c.c_int,c.c_int,c.c_double,c.c_int,c.POINTER(c.c_double),c.c_char_p];lib.swe_utc_to_jd.restype=c.c_int
    lib.swe_set_sid_mode.argtypes=[c.c_int,c.c_double,c.c_double];lib.swe_set_sid_mode.restype=None
    lib.swe_get_ayanamsa_ex.argtypes=[c.c_double,c.c_int,c.POINTER(c.c_double),c.c_char_p];lib.swe_get_ayanamsa_ex.restype=c.c_int
    lib.swe_houses_ex.argtypes=[c.c_double,c.c_int,c.c_double,c.c_double,c.c_int,c.POINTER(c.c_double),c.POINTER(c.c_double)];lib.swe_houses_ex.restype=c.c_int
    lib.swe_set_topo.argtypes=[c.c_double,c.c_double,c.c_double];lib.swe_set_topo.restype=None
    lib.swe_azalt.argtypes=[c.c_double,c.c_int,c.POINTER(c.c_double),c.c_double,c.c_double,c.POINTER(c.c_double),c.POINTER(c.c_double)];lib.swe_azalt.restype=None
    lib.swe_rise_trans.argtypes=[c.c_double,c.c_int,c.c_char_p,c.c_int,c.c_int,c.POINTER(c.c_double),c.c_double,c.c_double,c.POINTER(c.c_double),c.c_char_p];lib.swe_rise_trans.restype=c.c_int
    version=c.create_string_buffer(256);lib.swe_version(version)
    if version.value.decode()!=profile['native_version']:raise ValueError('SWISS_VERSION_MISMATCH')
    lib.swe_set_ephe_path(str(root/'ephe').encode())
    print(canonical({'ready':True,'manifest_digest':manifest_digest,'profile_digest':profile_digest,'native_version':version.value.decode()}),flush=True)
except Exception as failure:
    # The reason goes to stderr for whoever runs the worker; the protocol line stays generic.
    print('swiss-worker: not ready: '+type(failure).__name__+': '+str(failure),file=sys.stderr,flush=True)
    print(canonical({'ready':False,'error':'SWISS_DATA_UNAVAILABLE'}),flush=True);sys.exit(1)
start=int(datetime.datetime.fromisoformat(profile['utc_start'].replace('Z','+00:00')).timestamp()*1000)
stop=int(datetime.datetime.fromisoformat(profile['utc_end_exclusive'].replace('Z','+00:00')).timestamp()*1000)
SWISS,SPEED,TRUEPOS,J2000,EQUATORIAL,XYZ,ICRS=2,256,16,32,2048,4096,131072
SIDEREAL,TOPOCTR=65536,32768
PRESSURE_HPA,TEMPERATURE_C=1013.25,15.0
# Outside the UTC era the sky profile lets Swiss convert civil Universal Time itself.
millis=lambda text:int(datetime.datetime.fromisoformat(text.replace('Z','+00:00')).timestamp()*1000)
utc_era=(millis(profile['utc_era_start']),millis(profile['utc_era_end_exclusive'])) if mode=='sky' else None
FLAGS=SWISS|SPEED|TRUEPOS|J2000|EQUATORIAL|XYZ|ICRS
AU=149597870.7
bodies_spec=[('Sun',0,10),('Moon',1,301),('Mercury',2,1),('Venus',3,2),('Mars',4,4),('Jupiter',5,5),('Saturn',6,6),('Uranus',7,7),('Neptune',8,8),('Pluto',9,9),('Chiron',15,2002060)]
def state(tt,body):
    xx=(c.c_double*6)();error=c.create_string_buffer(256)
    returned=lib.swe_calc(tt,body,FLAGS,xx,error)
    if returned<0:raise ValueError('SWISS_CALCULATION_FAILED')
    if returned&7!=SWISS or returned&FLAGS!=FLAGS:raise ValueError('SWISS_BACKEND_REJECTED')
    if any(not math.isfinite(x) for x in xx):raise ValueError('SWISS_CALCULATION_FAILED')
    return np.array(xx[:3])*AU,np.array(xx[3:])*AU/86400,returned

def calculate(epoch,observer=None):
    if type(epoch)is not int or not start<=epoch<stop:raise ValueError('UNSUPPORTED_EPOCH')
    verify_files()
    d=datetime.datetime(1970,1,1,tzinfo=datetime.timezone.utc)+datetime.timedelta(milliseconds=epoch)
    if mode=='sky' and not utc_era[0]<=epoch<utc_era[1]:
        civil=(c.c_double*2)();error=c.create_string_buffer(256)
        if lib.swe_utc_to_jd(d.year,d.month,d.day,d.hour,d.minute,d.second+d.microsecond/1e6,1,civil,error)<0 or not math.isfinite(civil[0]):raise ValueError('SWISS_TIME_MISMATCH')
        # Before 1972 Swiss returns the instant unchanged as UT1; after the era it may differ by under a second.
        if abs((civil[1]-2440587.5)*86400000-epoch)>(1 if epoch<utc_era[0] else 1000):raise ValueError('SWISS_TIME_MISMATCH')
        return sky(epoch,civil[0],'UT1',civil[1],observer)
    utc=erfa.dtf2d('UTC',d.year,d.month,d.day,d.hour,d.minute,d.second+d.microsecond/1e6)
    tt_parts=erfa.taitt(*erfa.utctai(*utc));tt=sum(tt_parts)
    native_jd=(c.c_double*2)();error=c.create_string_buffer(256)
    ret=lib.swe_utc_to_jd(d.year,d.month,d.day,d.hour,d.minute,d.second+d.microsecond/1e6,1,native_jd,error)
    # Use verified ERFA UTC→TAI→TT. Swiss may treat stale UTC input as UT1;
    # such a discrepancy must fail rather than silently changing the time scale.
    if ret<0 or abs(native_jd[0]-tt)*86400>0.0001:raise ValueError('SWISS_TIME_MISMATCH')
    if mode=='apparent':return apparent(epoch,tt)
    if mode=='sky':return sky(epoch,tt,'UTC',native_jd[1],observer)
    rotation=erfa.ecm06(*tt_parts);equator=erfa.pmat06(*tt_parts)
    before_rotation=erfa.ecm06(tt_parts[0],tt_parts[1]-1/86400)
    after_rotation=erfa.ecm06(tt_parts[0],tt_parts[1]+1/86400)
    bodies=[];states=[]
    for name,body,target in bodies_spec:
        pos,velocity,returned=state(tt,body);ecliptic=rotation@pos;eq=equator@pos
        motion=rotation@velocity+((after_rotation-before_rotation)@pos)/2
        speed=(ecliptic[0]*motion[1]-ecliptic[1]*motion[0])/(ecliptic[0]**2+ecliptic[1]**2)*86400*180/math.pi
        bodies.append({'name':name,'longitude_deg':math.degrees(math.atan2(ecliptic[1],ecliptic[0]))%360,'latitude_deg':math.degrees(math.atan2(ecliptic[2],math.hypot(*ecliptic[:2]))),'declination_deg':math.degrees(math.atan2(eq[2],math.hypot(*eq[:2]))),'speed_deg_per_day':speed})
        states.append({'name':name,'target_id':target,'position_km':pos.tolist(),'velocity_km_s':velocity.tolist(),'distance_km':float(np.linalg.norm(pos)),'backend_flags':returned})
    verify_files()
    return {'schema':'qualion.swiss.geometry.v1','epoch_ms':epoch,'tt_jd':tt,'manifest_digest':manifest_digest,'profile_digest':profile_digest,'states':states,'chart':{'schema':'qualion.orion.chart.v2','epoch_ms':epoch,'timescale':'UTC','frame':profile['frame'],'zodiac':'tropical','ayanamsha_deg':None,'calculation_version':profile['calculation_version'],'source':'Swiss-DE441','assurance':'computed','bodies':bodies,'angles':None,'houses':None,'aspects':None},'corrections':'geometric-NONE','state_frame':'ICRF','declination_frame':profile['declination_frame'],'center_id':399}

def apparent(epoch,tt):
    bodies=[];methods=[]
    specs=[(name,body,'physical')for name,body,_ in bodies_spec]+[('MeanNode',10,'analytical-mean-node'),('TrueNode',11,'osculating-lunar-node')]
    for name,body,kind in specs:
        # Mathematical nodes are geometric points, not observed bodies.
        flags=SWISS|SPEED|(TRUEPOS if kind!='physical' else 0)
        ecl=(c.c_double*6)();eq=(c.c_double*6)();error=c.create_string_buffer(256)
        returned=lib.swe_calc(tt,body,flags,ecl,error)
        eq_returned=lib.swe_calc(tt,body,flags|EQUATORIAL,eq,error)
        expected=flags|(1536 if kind!='physical' else 0)
        if returned<0 or eq_returned<0:raise ValueError('SWISS_CALCULATION_FAILED')
        if returned!=expected or eq_returned!=(expected|EQUATORIAL):raise ValueError('SWISS_BACKEND_REJECTED')
        if any(not math.isfinite(x)for x in [*ecl,*eq]) or ecl[2]<=0:raise ValueError('SWISS_CALCULATION_FAILED')
        if abs(ecl[2]-eq[2])>1e-12:raise ValueError('SWISS_CALCULATION_FAILED')
        bodies.append({'name':name,'longitude_deg':ecl[0]%360,'latitude_deg':ecl[1],'declination_deg':eq[1],'speed_deg_per_day':ecl[3]})
        methods.append({'name':name,'kind':kind,'backend_flags':returned,'equatorial_backend_flags':eq_returned,'distance_au':ecl[2]})
    verify_files()
    return {'schema':'qualion.swiss.chart-calculation.v1','epoch_ms':epoch,'tt_jd':tt,'manifest_digest':manifest_digest,'profile_digest':profile_digest,'chart':{'schema':'qualion.orion.chart.v2','epoch_ms':epoch,'timescale':'UTC','frame':profile['frame'],'zodiac':'tropical','ayanamsha_deg':None,'calculation_version':profile['calculation_version'],'source':'Swiss-DE441','assurance':'computed','bodies':bodies,'angles':None,'houses':None,'aspects':None},'methods':methods,'corrections':profile['corrections'],'declination_frame':profile['declination_frame'],'center_id':399}

def separation_arcsec(a,b):return abs((a-b+540)%360-180)*3600

def observe(tt,ut,observer):
    lat,lon=float(observer['latitude']),float(observer['longitude'])
    error=c.create_string_buffer(256);cusps=(c.c_double*13)();ascmc=(c.c_double*10)()
    # Whole-sign houses exist at every latitude; only the two angles are reported.
    if lib.swe_houses_ex(ut,0,lat,lon,ord('W'),cusps,ascmc)<0 or not all(math.isfinite(x) for x in ascmc[:2]):raise ValueError('SWISS_CALCULATION_FAILED')
    lib.swe_set_topo(lon,lat,0.0)
    topo=(c.c_double*6)();returned=lib.swe_calc(tt,1,SWISS|SPEED|TOPOCTR,topo,error)
    if returned<0 or not returned&TOPOCTR or returned&7!=SWISS or any(not math.isfinite(x) for x in topo):raise ValueError('SWISS_BACKEND_REJECTED')
    place=(c.c_double*3)(lon,lat,0.0);ecliptic=(c.c_double*3)(topo[0],topo[1],topo[2]);horizon=(c.c_double*3)()
    lib.swe_azalt(ut,0,place,PRESSURE_HPA,TEMPERATURE_C,ecliptic,horizon)
    if any(not math.isfinite(x) for x in horizon):raise ValueError('SWISS_CALCULATION_FAILED')
    events={}
    for name,flag in [('moonrise_ms',1),('moonset_ms',2)]:
        when=c.c_double();status=lib.swe_rise_trans(ut,1,None,SWISS,flag,place,PRESSURE_HPA,TEMPERATURE_C,c.byref(when),error)
        # -2: the Moon does not cross the horizon here in the coming days.
        if status==-2:events[name]=None
        elif status<0 or not math.isfinite(when.value):raise ValueError('SWISS_CALCULATION_FAILED')
        else:events[name]=int(round((when.value-2440587.5)*86400))*1000
    # Swiss measures azimuth from south through west; report it from north through east.
    return {'latitude':lat,'longitude':lon,'angles':{'ascendant_deg':ascmc[0]%360,'midheaven_deg':ascmc[1]%360},'moon':{'longitude_deg':topo[0]%360,'latitude_deg':topo[1],'azimuth_deg':(horizon[0]+180)%360,'altitude_deg':horizon[1]},**events}

def sky(epoch,tt,timescale,ut,observer):
    result=apparent(epoch,tt)
    result['schema']='qualion.swiss.sky.v1';result['chart']['timescale']=timescale
    moon=next(b['longitude_deg'] for b in result['chart']['bodies'] if b['name']=='Moon')
    table=[]
    try:
        for item in profile['ayanamsa_systems']:
            lib.swe_set_sid_mode(item['sidereal_mode'],0,0)
            value=c.c_double();error=c.create_string_buffer(256)
            if lib.swe_get_ayanamsa_ex(tt,SWISS,c.byref(value),error)<0 or not math.isfinite(value.value) or not 0<=value.value<360:raise ValueError('SWISS_CALCULATION_FAILED')
            # The table must reproduce Swiss's own sidereal Moon, or it is not the ayanamsa of this frame.
            direct=(c.c_double*6)()
            if lib.swe_calc(tt,1,SWISS|SPEED|SIDEREAL,direct,error)<0 or separation_arcsec(moon-value.value,direct[0])>0.001:raise ValueError('SWISS_BACKEND_REJECTED')
            table.append({'system':item['system'],'degrees':value.value})
    finally:
        lib.swe_set_sid_mode(0,0,0)
    result['ayanamsa']=table
    result['observer']=None if observer is None else observe(tt,ut,observer)
    verify_files()
    return result

for line in sys.stdin:
    query=None
    try:
        if len(line)>1024:raise ValueError('INVALID_QUERY')
        query=json.loads(line)
        if type(query)is not dict or not {'id','epoch_ms'}<=set(query)<={'id','epoch_ms','observer'} or type(query['id'])is not int:raise ValueError('INVALID_QUERY')
        observer=query.get('observer')
        if observer is not None:
            if mode!='sky' or type(observer)is not dict or set(observer)!={'latitude','longitude'} or any(type(v)not in(int,float) or not math.isfinite(v) for v in observer.values()) or abs(observer['latitude'])>89.9 or abs(observer['longitude'])>180:raise ValueError('INVALID_QUERY')
        print(canonical({'id':query['id'],'result':calculate(query['epoch_ms'],observer)}),flush=True)
    except Exception as error:
        allowed=['UNSUPPORTED_EPOCH','SWISS_FILES_CHANGED','SWISS_BACKEND_REJECTED','SWISS_TIME_MISMATCH','INVALID_QUERY']
        code=str(error) if str(error)in allowed else 'SWISS_CALCULATION_FAILED'
        print(canonical({'id':query.get('id') if type(query)is dict else None,'error':code}),flush=True)
lib.swe_close()
