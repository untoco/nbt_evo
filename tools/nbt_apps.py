"""Opt-in app dependencies. Only fetch may contact upstream."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import sys

from nbt_fetch import CACHE, ROOT, download, image_info, run, snapshot

RECIPE = ROOT / 'tools/nbt-apps'
DATA = CACHE / 'apps'
READY = CACHE / 'apps.json'
BASE = (RECIPE / 'Dockerfile').read_text().split()[1]
IMAGE = 'nbt-evo-apps:0.27.0-1'
# The SDK tree pins each gitlink. Only these repositories are needed for libs-host/libs-qnx.
MODULES = {'libretro-common': 'libretro/libretro-common', 'font8x8': 'dhepper/font8x8',
           'EGL-Registry': 'KhronosGroup/EGL-Registry', 'OpenGL-Registry': 'KhronosGroup/OpenGL-Registry',
           'lvgl': 'lvgl/lvgl', 'mbedtls': 'Mbed-TLS/mbedtls'}


def archive(repo, commit, prefix, name, paths=()):
    store = CACHE / 'apps-git' / name
    if not store.exists():
        run(['git', 'init', '--bare', str(store)])
    git = ['git', '-C', str(store)]
    if subprocess.run(git + ['cat-file', '-e', commit + '^{commit}'], stderr=subprocess.DEVNULL).returncode:
        run(git + ['fetch', '--progress', '--no-tags', '--depth=1', 'https://github.com/' + repo + '.git', commit])
    print('Exporting', repo, commit, flush=True)
    run(git + ['archive', '--format=tar', '--prefix=' + prefix + '/',
               '--output=' + str(DATA / (name + '.tar')), commit, *paths])
    return git


def inputs():
    recipes = [p for p in RECIPE.iterdir() if p.is_file()]
    return snapshot([DATA, *recipes, ROOT / 'tools/nbt-prefetch.sh', Path(__file__).resolve()])


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    READY.unlink(missing_ok=True)
    lock = json.loads((RECIPE / 'lock.json').read_text())
    if not image_info(BASE, 'amd64'):
        run(['docker', 'pull', '--platform', 'linux/amd64', BASE])
    download(lock['toolchain'], DATA / 'llvm.tar.xz', lock['sha256'])
    sdk = archive('NBTFoundry/sdk', lock['sdk'], 'sdk', 'sdk')
    for name, repo in MODULES.items():
        path = 'third_party/' + name
        entry = subprocess.check_output(sdk + ['ls-tree', lock['sdk'], path], text=True).split()
        if len(entry) != 4 or entry[:2] != ['160000', 'commit'] or entry[3] != path:
            raise ValueError('Missing SDK gitlink ' + path)
        archive(repo, entry[2], 'sdk/' + path, name)
    archive('NBTFoundry/manager', lock['manager'], 'manager', 'manager', ['tools'])
    for folder in ('lists', 'archives'):
        (DATA / 'apt' / folder / 'partial').mkdir(parents=True, exist_ok=True)
    run(['docker', 'run', '--rm', '--pull', 'never', '--platform', 'linux/amd64',
         '-v', f'{DATA}/apt:/cache', '-v', f'{DATA}/apt/lists:/var/lib/apt/lists',
         '-v', f'{DATA}/apt/archives:/var/cache/apt/archives', '-v', f'{RECIPE}:/recipes:ro',
         '-v', f'{ROOT}/tools/nbt-prefetch.sh:/prefetch.sh:ro', BASE, 'sh', '/prefetch.sh', 'apt'])
    if not any((DATA / 'apt/archives').glob('*.deb')):
        raise ValueError('APT cache is empty')
    temp = READY.with_suffix('.tmp')
    temp.write_text(json.dumps(inputs(), indent=2))
    temp.replace(READY)
    print('Next: ./tools/nbt-env setup --components apps')


def check():
    if not READY.is_file():
        raise ValueError('Run ./tools/nbt-env fetch --components apps first')
    files = json.loads(READY.read_text())
    if files != inputs() or any(p.is_symlink() for p in DATA.rglob('*')):
        raise ValueError('App inputs changed. Run ./tools/nbt-env fetch --components apps')
    if not image_info(BASE, 'amd64'):
        raise ValueError('Missing apps base image')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['fetch', 'check', 'build'])
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'fetch':
            fetch()
            return
        check()
        if args.action == 'build':
            run(['docker', 'build', '--network', 'none', '--platform', 'linux/amd64',
                 '--build-context', 'inputs=' + str(DATA), '-t', IMAGE, str(RECIPE)])


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
