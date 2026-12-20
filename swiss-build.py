"""Build locally from verified upstream files; retain the upstream license notices."""
import hashlib,json,pathlib,subprocess,sys
base=pathlib.Path(__file__).parent
root=pathlib.Path(sys.argv[1]).resolve()
manifest=json.loads((base/'swiss-manifest.json').read_text())
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False)
for item in manifest['files']:
    data=(root/item['path']).read_bytes()
    if len(data)!=item['bytes'] or hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('SWISS_SOURCE_MISMATCH')
# Force rebuilding: stale object files must not become trusted library inputs.
for name in ['swedate','swehouse','swejpl','swemmoon','swemplan','sweph','swephlib','swecl','swehel']:
    (root/(name+'.o')).unlink(missing_ok=True)
(root/'libswe.so').unlink(missing_ok=True)
subprocess.run(['make','-C',str(root),'-j4','libswe.so'],check=True)
binary=(root/'libswe.so').read_bytes()
receipt={'schema':'qualion.swiss.local-build.v1','manifest_digest':hashlib.sha256(canonical(manifest).encode()).hexdigest(),'library_name':'libswe.so','library_bytes':len(binary),'library_sha256':hashlib.sha256(binary).hexdigest()}
(root/'runtime-build.json').write_text(canonical(receipt)+'\n')
print('Verified local Swiss build receipt written')
