"""
Builds the moving sky: site/sky/. Run hourly by .github/workflows/daily.yml.

  past 24 hours  - Meteosat pictures from EUMETSAT, one an hour. Ones already on the live site are copied from there,
                   so a normal run asks EUMETSAT for a single new picture.
  next 48 hours  - the Met Office's 2 km UK forecast (open data on AWS, no key), drawn over a clear map as it would
                   look from above: low, middle and high cloud lit from the south, rain in blue.
  grid.json      - cloud, rain and temperature on a coarse grid, for the symbols and for any tapped place.
"""
import base64, io, json, math, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import h5py, numpy as np, requests
from PIL import Image, ImageFilter
from pyproj import CRS, Transformer

BOX = (-930000, 6390000, 230000, 8130000)
W, H = 720, 1080            # pictures
GW, GH = 44, 66             # grid
PAST, AHEAD = 24, 48
SITE = os.environ.get('SITE_URL', 'https://arunkrism.github.io/fair-to-middling')
OUT = Path(__file__).resolve().parent.parent / 'site' / 'sky'
S3 = 'https://met-office-atmospheric-model-data.s3.eu-west-2.amazonaws.com/uk-deterministic-2km'
OUT.mkdir(parents=True, exist_ok=True)
net = requests.Session(); net.headers['user-agent'] = 'fair-to-middling hourly job'
now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
st = lambda t: t.strftime('%Y%m%dT%H')

def old(name):
    """A file from the live site, so that nothing is fetched or drawn twice."""
    try:
        r = net.get(f'{SITE}/sky/{name}', timeout=20)
        return r.content if r.ok else None
    except requests.RequestException:
        return None

# ---------- where each output pixel falls on the model's grid
tf = None
def sampler(w, h, attrs):
    global tf
    if tf is None:
        crs = CRS.from_cf({k: (v.decode() if isinstance(v, bytes) else v.item() if hasattr(v, 'item') else v) for k, v in attrs.items()})
        tf = Transformer.from_crs(3857, crs, always_xy=True)
    x = BOX[0] + (np.arange(w) + .5) / w * (BOX[2] - BOX[0]); y = BOX[3] - (np.arange(h) + .5) / h * (BOX[3] - BOX[1])
    return tf.transform(*np.meshgrid(x, y))
pos = {}
def field(run, lead, name):
    """One model field as {'big': HxW, 'grid': GHxGW}."""
    valid = run + timedelta(hours=lead)
    url = f'{S3}/{run:%Y%m%dT%H00Z}/{valid:%Y%m%dT%H00Z}-PT{lead:04d}H00M-{name}.nc'
    for k in range(3):
        try:
            r = net.get(url, timeout=60)
            if r.status_code in (403, 404): raise FileNotFoundError(url)
            r.raise_for_status(); break
        except requests.RequestException:
            if k == 2: raise
            time.sleep(2 + 3 * k)
    with h5py.File(io.BytesIO(r.content)) as f:
        ys, xs = f['projection_y_coordinate'][:], f['projection_x_coordinate'][:]
        v = next(d for d in f.values() if isinstance(d, h5py.Dataset) and d.shape == (len(ys), len(xs)))
        a = v[:].astype('f4')
        fill = v.attrs.get('_FillValue')
        if fill is not None: a[a == np.ravel(fill)[0]] = 0
        a = a * float(np.ravel(v.attrs.get('scale_factor', 1))[0]) + float(np.ravel(v.attrs.get('add_offset', 0))[0])
        if 'big' not in pos:
            gm = v.attrs['grid_mapping']; gm = gm.decode() if isinstance(gm, bytes) else gm
            at = {k: q for k, q in f[gm].attrs.items() if not k.startswith(('DIM', 'CLASS', 'NAME', '_Netcdf', 'REF'))}
            for key, (w, h) in {'big': (W, H), 'grid': (GW, GH)}.items():
                X, Y = sampler(w, h, at)
                pos[key] = ((Y - ys[0]) / (ys[1] - ys[0]), (X - xs[0]) / (xs[1] - xs[0]))
    out = {}
    for key, (j, i) in pos.items():
        j = np.clip(j, 0, a.shape[0] - 1.001); i = np.clip(i, 0, a.shape[1] - 1.001); j0, i0 = j.astype(int), i.astype(int); q, p = j - j0, i - i0
        out[key] = (a[j0, i0] * (1-q) * (1-p) + a[j0, i0+1] * (1-q) * p + a[j0+1, i0] * q * (1-p) + a[j0+1, i0+1] * q * p)
    return out

# ---------- drawing
def base_map():
    b = old('base.webp')
    if not b:
        r = net.get('https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi', timeout=60, params=dict(SERVICE='WMS', REQUEST='GetMap', VERSION='1.3.0',
            LAYERS='BlueMarble_NextGeneration', STYLES='', FORMAT='image/jpeg', CRS='EPSG:3857', BBOX=','.join(map(str, BOX)), WIDTH=W, HEIGHT=H))
        r.raise_for_status()
        a = np.asarray(Image.open(io.BytesIO(r.content)).convert('RGB')).astype('f4') / 255
        a = np.clip(a ** .62 * 1.02 + np.array([.0, .02, .035]), 0, 1)      # lifted towards Meteosat's paler colours
        q = io.BytesIO(); Image.fromarray((a * 255).astype('u1')).save(q, 'WEBP', quality=88); b = q.getvalue()
    (OUT / 'base.webp').write_bytes(b)
    return np.asarray(Image.open(io.BytesIO(b)).convert('RGB')).astype('f4') / 255

def city_lights():
    b = old('lights.webp')
    if not b:
        try:
            r = net.get('https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi', timeout=60, params=dict(SERVICE='WMS', REQUEST='GetMap', VERSION='1.3.0',
                LAYERS='VIIRS_Black_Marble', STYLES='', FORMAT='image/jpeg', CRS='EPSG:3857', BBOX=','.join(map(str, BOX)), WIDTH=W, HEIGHT=H, TIME='2016-01-01'))
            im = Image.open(io.BytesIO(r.content)).convert('L'); q = io.BytesIO(); im.save(q, 'WEBP', quality=85); b = q.getvalue()
        except Exception as e: print('no city lights', repr(e)[:120]); return np.zeros((H, W), 'f4')
    (OUT / 'lights.webp').write_bytes(b)
    return np.clip((np.asarray(Image.open(io.BytesIO(b)).convert('L')).astype('f4') / 255 - .28) / .5, 0, 1)

def sun(t):
    """Height of the sun over each pixel, in degrees."""
    n = (t - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    g = math.radians(357.529 + .98560028 * n); L = math.radians(280.459 + .98564736 * n) + math.radians(1.915) * math.sin(g) + math.radians(.02) * math.sin(2 * g)
    e = math.radians(23.439); ra = math.atan2(math.cos(e) * math.sin(L), math.cos(L)); dec = math.asin(math.sin(e) * math.sin(L))
    lon = np.radians((BOX[0] + (np.arange(W) + .5) / W * (BOX[2] - BOX[0])) / 6378137 * 180 / math.pi)[None, :]
    my = (BOX[3] - (np.arange(H) + .5) / H * (BOX[3] - BOX[1])) / 6378137; lat = (2 * np.arctan(np.exp(my)) - math.pi / 2)[:, None]
    ha = math.radians((280.46062 + 360.98564737 * n) % 360) + lon - ra
    return np.degrees(np.arcsin(np.sin(lat) * math.sin(dec) + np.cos(lat) * math.cos(dec) * np.cos(ha)))

def blur(a, r): return np.asarray(Image.fromarray((np.clip(a, 0, 1) * 255).astype('u1')).filter(ImageFilter.GaussianBlur(r))).astype('f4') / 255
def draw(t, base, low, med, high, rain):
    low, med, high = [np.clip(x, 0, 1) for x in (low, med, high)]
    cover = 1 - (1 - .93 * low ** 1.15) * (1 - .86 * med ** 1.15) * (1 - .5 * high ** 1.3)
    depth = blur(.45 * low + .4 * med + .3 * high, 2.2)
    dy, dx = np.gradient(depth); relief = np.clip((-dy * 1.0 + dx * .25) * 5.5, -.16, .16)   # lit from the south
    white = np.clip(.8 + .16 * depth + relief, .5, 1)[..., None] * np.array([.97, .985, 1.])
    shade = blur(np.roll(cover, (-4, 0), (0, 1)), 3)[..., None]
    img = base * (1 - .3 * shade); img = img * (1 - cover[..., None]) + white * cover[..., None]
    day = np.clip((sun(t) + 6) / 12, 0, 1)[..., None]
    night = img * np.array([.20, .25, .38]) + np.array([.02, .028, .055])
    night = night + (lights * (1 - .8 * cover))[..., None] * np.array([1., .8, .5])
    img = night * (1 - day) + img * day
    mm = np.clip(rain, 0, None) * 3.6e6                                                    # m/s to mm/h
    a = (np.clip((mm - .08) / .5, 0, 1) * .8)[..., None]; k = np.clip(np.log1p(mm) / math.log(9), 0, 1)[..., None]
    img = img * (1 - a) + a * ((1 - k) * np.array([.25, .62, 1.]) + k * np.array([.02, .16, .85]))
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype('u1'))

# ---------- 1. satellite
sats = []
for h in range(PAST, -1, -1):
    t = now - timedelta(hours=h); name = f's-{st(t)}.webp'; b = old(name)
    if not b:
        if datetime.now(timezone.utc) < t + timedelta(minutes=22): continue
        try:
            r = net.get('https://view.eumetsat.int/geoserver/wms', timeout=60, params=dict(service='WMS', version='1.3.0', request='GetMap', layers='mtg_fd:rgb_geocolour',
                styles='', format='image/jpeg', crs='EPSG:3857', bbox=','.join(map(str, BOX)), width=W, height=H, bgcolor='0x000000', time=f'{t:%Y-%m-%dT%H}:00:00.000Z'))
            if not r.ok or 'jpeg' not in r.headers.get('content-type', ''): print('no picture for', st(t)); continue
            im = Image.open(io.BytesIO(r.content)).convert('RGB')
            if np.asarray(im).max() < 12: print('empty picture', st(t)); continue
            q = io.BytesIO(); im.save(q, 'WEBP', quality=68, method=6); b = q.getvalue(); time.sleep(1)
        except requests.RequestException as e: print('satellite', st(t), e); continue
    (OUT / name).write_bytes(b); sats.append(t)
print('satellite pictures', len(sats))

# ---------- 2. forecast
def ready(run, lead):
    v = run + timedelta(hours=lead)
    try: return net.head(f'{S3}/{run:%Y%m%dT%H00Z}/{v:%Y%m%dT%H00Z}-PT{lead:04d}H00M-temperature_at_screen_level.nc', timeout=20).ok
    except requests.RequestException: return False
need = lambda r: int((now + timedelta(hours=AHEAD) - r).total_seconds() // 3600)
run = next((r for r in (now - timedelta(hours=h) for h in range(2, 25)) if need(r) <= 54 and ready(r, need(r))), None)
state = json.loads(old('sky.json') or '{}'); grid = json.loads(old('grid.json') or '{}')
keep = {}
if grid.get('hours'):
    n = GW * GH
    raw = {k: np.frombuffer(base64.b64decode(grid[k]), 'u1').reshape(-1, n) for k in ('cloud', 'rain', 'temp')}
    keep = {t: {k: raw[k][i] for k in raw} for i, t in enumerate(grid['hours'])}
def pack(c, r, t):
    mm = np.clip(r, 0, None) * 3.6e6
    return dict(cloud=np.round(np.clip(c, 0, 1) * 20).astype('u1').ravel(), rain=np.clip(np.round(mm * 10), 0, 250).astype('u1').ravel(), temp=np.clip(np.round(t - 273.15 + 60), 0, 255).astype('u1').ravel())
if run is None:
    print('no usable forecast run'); fresh = False; run_id = state.get('run')
else:
    run_id = st(run); fresh = run_id != state.get('run'); print('forecast run', run_id, 'new' if fresh else 'already drawn')
fc = []
base = base_map(); lights = city_lights()
def one(t):
    name = f'f-{run_id}-{st(t)}.webp'
    if not fresh or run is None:
        b = old(name)
        if b and st(t) in keep: (OUT / name).write_bytes(b); return t
        if run is None: return None
    lead = int((t - run).total_seconds() // 3600)
    try: low, med, high, tot, rain, temp = [field(run, lead, n) for n in ('cloud_amount_of_low_cloud', 'cloud_amount_of_medium_cloud', 'cloud_amount_of_high_cloud', 'cloud_amount_of_total_cloud', 'precipitation_rate', 'temperature_at_screen_level')]
    except Exception as e: print('forecast', st(t), repr(e)[:160]); return None
    draw(t, base, low['big'], med['big'], high['big'], rain['big']).save(OUT / name, 'WEBP', quality=66, method=5)
    keep[st(t)] = pack(tot['grid'], rain['grid'], temp['grid']); return t
first = (sats[-1] if sats else now) + timedelta(hours=1)
hours = [first + timedelta(hours=k) for k in range(int((now + timedelta(hours=AHEAD) - first).total_seconds() // 3600) + 1)]
if hours: fc = [one(hours[0])]
with ThreadPoolExecutor(3) as ex: fc += list(ex.map(one, hours[1:]))
fc = [t for t in fc if t]
print('forecast pictures', len(fc))
# The past's symbols come from the forecast run that was current at the time.
def past(t):
    if st(t) in keep: return
    for back in range(0, 13):
        r = t - timedelta(hours=back)
        if r.hour % 3: continue
        try: keep[st(t)] = pack(*[field(r, back, n)['grid'] for n in ('cloud_amount_of_total_cloud', 'precipitation_rate', 'temperature_at_screen_level')]); return
        except Exception: continue
if pos:
    with ThreadPoolExecutor(4) as ex: list(ex.map(past, sats))
if len(fc) < 24 or len(sats) < 6: print('too little to publish'); sys.exit(1)
hrs = [t for t in [st(x) for x in sats + fc] if t in keep]
(OUT / 'grid.json').write_text(json.dumps(dict(w=GW, h=GH, hours=hrs, **{k: base64.b64encode(np.concatenate([keep[t][k] for t in hrs]).tobytes()).decode() for k in ('cloud', 'rain', 'temp')})))
(OUT / 'sky.json').write_text(json.dumps(dict(updated=datetime.now(timezone.utc).isoformat()[:16] + 'Z', run=run_id,
    frames=[dict(t=st(t), src=f's-{st(t)}.webp', kind='satellite') for t in sats] + [dict(t=st(t), src=f'f-{run_id}-{st(t)}.webp', kind='forecast') for t in fc])))
print('done', sum(f.stat().st_size for f in OUT.iterdir()) // 1024, 'KB')
