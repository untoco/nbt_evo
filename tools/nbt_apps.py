"""Opt-in app dependencies. Only fetch may contact upstream."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import tempfile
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


def fetch_apt():
    # The Docker daemon may run in a VM without a shared host filesystem.
    apt = DATA / 'apt'
    apt.mkdir(exist_ok=True)
    command = """set -eu
        test -s /prefetch.sh && test -s /apt-packages.txt || exit 2
        mkdir -p /recipes /cache /var/lib/apt/lists/partial /var/cache/apt/archives/partial
        mv /apt-packages.txt /recipes/
        sh /prefetch.sh apt
        mv /var/lib/apt/lists /cache/lists
        mv /var/cache/apt/archives /cache/archives
        chmod -R a+rX /cache
    """
    cid = subprocess.check_output(['docker', 'create', '--pull', 'never', '--platform',
                                   'linux/amd64', BASE, 'sh', '-ec', command], text=True).strip()
    try:
        run(['docker', 'cp', ROOT / 'tools/nbt-prefetch.sh', cid + ':/prefetch.sh'])
        run(['docker', 'cp', RECIPE / 'apt-packages.txt', cid + ':/apt-packages.txt'])
        for name, target in [('lists', '/var/lib/apt'), ('archives', '/var/cache/apt')]:
            if (apt / name).is_dir():
                run(['docker', 'cp', apt / name, cid + ':' + target + '/'])
        run(['docker', 'start', '-a', cid])
        with tempfile.TemporaryDirectory(dir=DATA) as stage:
            received = Path(stage) / 'new'
            run(['docker', 'cp', cid + ':/cache', received])
            if not any((received / 'archives').glob('*.deb')) or not any((received / 'lists').glob('*_InRelease')):
                raise ValueError('Docker returned incomplete APT archives or indexes')
            # Replace only the generated cache after checking both directories.
            apt.rename(Path(stage) / 'previous')
            try:
                received.rename(apt)
            except OSError:
                (Path(stage) / 'previous').rename(apt)
                raise
    finally:
        subprocess.run(['docker', 'rm', '-f', cid], stdout=subprocess.DEVNULL)


def check_docker_space():
    # Host disk statistics do not reflect the Docker VM or its reserved blocks.
    output = subprocess.check_output(
        ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none',
         '--platform', 'linux/amd64', '--user', '_apt', BASE, 'df', '-Pk', '/tmp'],
        text=True)
    available = int(output.splitlines()[-1].split()[3])
    if available <= 0:
        raise ValueError('Docker /tmp has no free space for _apt. Check docker system df '
                         'and free Docker storage before retrying.')
    print(f'Docker /tmp available: {available / 1024**2:.2f} GiB', flush=True)


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    lock = json.loads((RECIPE / 'lock.json').read_text())
    if not image_info(BASE, 'amd64'):
        run(['docker', 'pull', '--platform', 'linux/amd64', BASE])
    check_docker_space()
    READY.unlink(missing_ok=True)
    download(lock['toolchain'], DATA / 'llvm.tar.xz', lock['sha256'])
    sdk = archive('NBTFoundry/sdk', lock['sdk'], 'sdk', 'sdk')
    for name, repo in MODULES.items():
        path = 'third_party/' + name
        entry = subprocess.check_output(sdk + ['ls-tree', lock['sdk'], path], text=True).split()
        if len(entry) != 4 or entry[:2] != ['160000', 'commit'] or entry[3] != path:
            raise ValueError('Missing SDK gitlink ' + path)
        archive(repo, entry[2], 'sdk/' + path, name)
    archive('NBTFoundry/manager', lock['manager'], 'manager', 'manager', ['tools'])
    fetch_apt()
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
            check_docker_space()
            run(['docker', 'build', '--network', 'none', '--platform', 'linux/amd64',
                 '--build-context', 'inputs=' + str(DATA), '-t', IMAGE, str(RECIPE)])


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
