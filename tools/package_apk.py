from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
with ZipFile('build/resources.apk') as resources, ZipFile('build/unsigned.apk','w',ZIP_DEFLATED) as apk:
    for name in resources.namelist():
        apk.writestr(name,resources.read(name))
    apk.write('build/dex/classes.dex','classes.dex')
    for root in ('app/assets','app/lib'):
        for path in Path(root).rglob('*'):
            if path.is_file():
                apk.write(path,path.relative_to('app').as_posix())
