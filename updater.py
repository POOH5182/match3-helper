"""프로그램 안에서 새 버전 확인 + 내려받기"""
import json, os, re, shutil, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def local_version():
    try:
        return json.load(open(os.path.join(HERE, 'version.json'), encoding='utf-8'))['version']
    except Exception:
        return '0.0.0'


def _v(s):
    return tuple(int(x) for x in s.split('.'))


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'match3-helper', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def _fresh(base_url):
    """raw.githubusercontent.com/주인/저장소/main/ 주소는 최대 5분 늦게 바뀔 수 있어서,
    가장 최근 커밋 주소로 바꿔서 바로 최신 파일을 받음 (실패하면 원래 주소 그대로)"""
    base = base_url.rstrip('/') + '/'
    m = re.match(r'https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/$', base)
    if not m:
        return base
    try:
        owner, repo, branch = m.groups()
        info = json.loads(_get(f'https://api.github.com/repos/{owner}/{repo}/commits/{branch}').decode('utf-8'))
        return f'https://raw.githubusercontent.com/{owner}/{repo}/{info["sha"]}/'
    except Exception:
        return base


def check(base_url):
    """새 버전이 있으면 (버전, 설명, 파일목록), 없으면 None"""
    if not base_url:
        return None
    base = _fresh(base_url)
    info = json.loads(_get(base + 'version.json').decode('utf-8'))
    if _v(info['version']) > _v(local_version()):
        return info['version'], info.get('notes', ''), info['files']
    return None


def install(base_url, files):
    """파일을 임시 폴더에 전부 받은 뒤, 전부 성공했을 때만 바꿔 넣음"""
    base = _fresh(base_url)
    tmp = tempfile.mkdtemp(prefix='m3upd_')
    for f in files:
        if '/' in f or '\\' in f or f.startswith('.'):
            raise ValueError('잘못된 파일 이름: ' + f)
        data = _get(base + urllib.request.quote(f))
        open(os.path.join(tmp, f), 'wb').write(data)
    backup = os.path.join(HERE, 'backup')
    os.makedirs(backup, exist_ok=True)
    for f in files:
        dst = os.path.join(HERE, f)
        if os.path.exists(dst):
            shutil.copy2(dst, os.path.join(backup, f))
        shutil.move(os.path.join(tmp, f), dst)
    shutil.rmtree(tmp, ignore_errors=True)


def restart():
    os.execv(sys.executable, [sys.executable] + sys.argv)
