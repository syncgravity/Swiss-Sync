"""Build locally from verified upstream files; retain the upstream license notices."""
import ctypes,hashlib,json,pathlib,platform,subprocess,sys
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
# The upstream Makefile names the shared library libswe.dylib on macOS and libswe.so elsewhere.
library='libswe.dylib' if platform.system()=='Darwin' else 'libswe.so'
for name in ['libswe.so','libswe.dylib']:(root/name).unlink(missing_ok=True)
command=['make','-C',str(root),'-j4',library]
# On macOS the compiler's default architecture can differ from this interpreter's (a
# Rosetta shell, or a conda toolchain); build for the Python that will load the library.
if platform.system()=='Darwin':command.insert(1,'CC=cc -arch '+platform.machine())
subprocess.run(command,check=True)
# Prove this interpreter can load what was built before recording it.
try:ctypes.CDLL(str(root/library))
except OSError as error:sys.exit('SWISS_BUILD_UNLOADABLE: '+library+' was built but this Python ('+platform.machine()+') cannot load it: '+str(error))
binary=(root/library).read_bytes()
receipt={'schema':'qualion.swiss.local-build.v1','manifest_digest':hashlib.sha256(canonical(manifest).encode()).hexdigest(),'library_name':library,'library_bytes':len(binary),'library_sha256':hashlib.sha256(binary).hexdigest()}
(root/'runtime-build.json').write_text(canonical(receipt)+'\n')
print('Verified local Swiss build receipt written')
