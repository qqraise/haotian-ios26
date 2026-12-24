import plistlib
import json

p = plistlib.load(open('/home/tomid/ipsw/BuildManifest.plist', 'rb'))
bi = p['BuildIdentities'][0]
for name in ('OS', 'Cryptex1,SystemOS', 'Cryptex1,AppOS', 'Ap,ExclaveOS'):
    comp = bi['Manifest'].get(name)
    if not comp:
        continue
    print('=' * 20, name)
    print(json.dumps({k: v for k, v in comp.items() if k != 'Digest'},
                     indent=1, default=str)[:1200])

print('=' * 20, 'top-level keys')
print([k for k in p.keys()])
