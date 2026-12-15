import json,os,secrets,re
here=os.path.dirname(os.path.abspath(__file__))
site=os.path.dirname(here)
mp=os.path.join(here,'pages-map.json')
m=json.load(open(mp)) if os.path.exists(mp) else {}
tpl=open(os.path.join(site,'template.html')).read()
slugs=['global-talent','global-events','click','regional-events','brand-studio','connectivity','l-and-d']
for s in slugs:
    if not os.path.exists(os.path.join(site,'data',s+'.json')): print('skip (no data)',s); continue
    tok=(m.get(s) or None) or f"{s}-{secrets.token_hex(5)}"
    m[s]=tok
    os.makedirs(os.path.join(site,tok),exist_ok=True)
    open(os.path.join(site,tok,'index.html'),'w').write(tpl.replace('__SLUG__',s).replace('__BASE__','../'))
json.dump(m,open(mp,'w'),indent=2)
gt=m.get('global-talent')
if gt:
    open(os.path.join(site,'index.html'),'w').write(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>Redirecting…</title><meta http-equiv="refresh" content="0; url={gt}/"><script>location.replace("{gt}/")</script></head><body style="background:#0A211F;color:#F7F9F2;font-family:sans-serif;padding:40px">Taking you to the live project pulse… <a style="color:#D8FF85" href="{gt}/">Continue</a></body></html>')
print(json.dumps(m,indent=2))
