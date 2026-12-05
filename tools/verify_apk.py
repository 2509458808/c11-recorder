import hashlib,json
from pathlib import Path
from zipfile import ZipFile
from loguru import logger
logger.remove()
from androguard.core.apk import APK
path=Path('dist/c11-personal-0.1.9.apk')
a=APK(str(path))
assert a.get_package()=='cn.personal.c11recorder'
assert a.get_min_sdk_version()=='28' and a.get_target_sdk_version()=='28'
assert a.get_main_activity()=='cn.personal.c11recorder.MainActivity'
assert 'cn.personal.c11recorder.CaptureService' in a.get_services()
with ZipFile(path) as z:
    names=json.loads(Path('app/native-assets.json').read_text(encoding='utf8'))
    for name,digest in names.items():
        assert hashlib.sha256(z.read(name)).hexdigest()==digest,name
        assert z.read(name)==(Path('app')/name).read_bytes(),name
    assert len(z.read('classes.dex'))>1000
    assert not any(n.startswith('lib/') and '/arm64-v8a/' not in n for n in z.namelist())
Path('dist/SHA256.txt').write_text(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n',encoding='ascii')
print('APK package / SDK / entry / 8 original native assets: verified')
