"""Fetch pinned upstream Swiss files for local verification. No runtime network."""
import hashlib, json, pathlib, sys, urllib.request
manifest = json.loads((pathlib.Path(__file__).parent / 'swiss-manifest.json').read_text())
root = pathlib.Path(sys.argv[1]); root.mkdir(parents=True, exist_ok=True)
for item in manifest['files']:
    target = root / item['path']; target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and len(target.read_bytes()) == item['bytes'] and hashlib.sha256(target.read_bytes()).hexdigest() == item['sha256']:
        continue
    temporary = target.with_name(target.name + '.download')
    try:
        with urllib.request.urlopen(item['url'], timeout=60) as response, temporary.open('wb') as out:
            total = 0
            while chunk := response.read(1048576):
                total += len(chunk)
                if total > item['bytes']: raise ValueError('SWISS_SIZE_MISMATCH')
                out.write(chunk)
        if total != item['bytes'] or hashlib.sha256(temporary.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('SWISS_HASH_MISMATCH')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
print('Pinned Swiss source and data verified')
