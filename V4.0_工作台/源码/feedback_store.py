"""反馈独立于查色开关与更新源。仅在用户提交、补传、查看、处理时访问共享目录。"""
import base64
import hashlib
import io
import zipfile
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

import dd
import updater

ROOT = Path(updater.DEFAULT_MANIFEST).parent / '用户反馈'
OUTBOX = Path(dd.APP_DIR) / '反馈待发送'
ADMIN_FILE = Path(dd.APP_DIR) / '反馈管理.pfx.dpapi'
PUBLIC_FILE = Path(__file__).with_name('feedback_recipient.cer')
STATES = ('待处理', '处理中', '已解决')
FIELDS = ('created_at', 'type', 'satisfaction', 'content', 'contact', 'app_version')
LIMIT = 256 * 1024
MAX_IMAGES = 3
IMAGE_LIMIT = 3 * 1024 * 1024
MAX_EDGE = 2560

# 使用系统 .NET CMS 封装反馈。管理凭据由 Windows DPAPI 保护，仅在本机用户目录中。
# 用户文本通过标准输入传送，绝不拼进 PowerShell 命令或进程参数。
_COMMON = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$data = [Console]::In.ReadLine() | ConvertFrom-Json
function Write-Bytes([byte[]]$bytes) { [Console]::WriteLine([Convert]::ToBase64String($bytes)) }
"""
_ENCRYPT = r"""
$cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new([Convert]::FromBase64String($data.cert))
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $content = [Security.Cryptography.Pkcs.ContentInfo]::new([Convert]::FromBase64String($line))
    $alg = [Security.Cryptography.Pkcs.AlgorithmIdentifier]::new([Security.Cryptography.Oid]::new('2.16.840.1.101.3.4.1.42'))
    $cms = [Security.Cryptography.Pkcs.EnvelopedCms]::new($content,$alg)
    $cms.Encrypt([Security.Cryptography.Pkcs.CmsRecipient]::new($cert))
    Write-Bytes $cms.Encode()
}
"""
_DECRYPT = r"""
$protected = [Convert]::FromBase64String($data.key)
$pfx = [Security.Cryptography.ProtectedData]::Unprotect($protected,$null,'CurrentUser')
$cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new($pfx,'',[Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet)
if ([Convert]::ToBase64String($cert.RawData) -ne $data.cert) { throw 'wrong recipient' }
$keys = [Security.Cryptography.X509Certificates.X509Certificate2Collection]::new($cert)
foreach ($item in $data.messages) {
    try {
        $cms = [Security.Cryptography.Pkcs.EnvelopedCms]::new()
        $cms.Decode([Convert]::FromBase64String([Console]::In.ReadLine()))
        $cms.Decrypt($keys)
        $index = 0
        if ($item.state) {
            $bytes = [Security.Cryptography.ProtectedData]::Unprotect(
                [Convert]::FromBase64String($item.state), [Text.Encoding]::ASCII.GetBytes($item.id), 'CurrentUser')
            $index = $bytes[0]
        }
        [Console]::WriteLine([string]$index + ':' + [Convert]::ToBase64String($cms.ContentInfo.Content))
    } catch { [Console]::WriteLine('INVALID') }
}
"""


_PROTECT_STATUS = r"""
Write-Bytes ([Security.Cryptography.ProtectedData]::Protect(
    [byte[]]@($data.index), [Text.Encoding]::ASCII.GetBytes($data.id), 'CurrentUser'))
"""


def _b64(data):
    return base64.b64encode(data).decode('ascii')


def _windows(script, bodies=(), **payload):
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    # 图片以独立行输入，避免 Windows PowerShell 的 JSON 长度上限。
    lines = [json.dumps(payload), *(_b64(body) for body in bodies)]
    result = subprocess.run(
        [str(shell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _COMMON + script],
        input=('\n'.join(lines) + '\n').encode('ascii'), capture_output=True, timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError('反馈加密组件无法运行，请检查 Windows PowerShell 和本机管理凭据。')
    return result.stdout.decode('ascii').splitlines()


def _check_image(data):
    from PIL import Image
    if not isinstance(data, bytes) or not 0 < len(data) <= IMAGE_LIMIT:
        raise ValueError('单张截图处理后不能超过 3 MB。')
    with Image.open(io.BytesIO(data), formats=('PNG', 'JPEG')) as image:
        if max(image.size) > MAX_EDGE:
            raise ValueError('截图分辨率过高。')
        image.verify()


def _seal(record, images=()):
    if len(images) > MAX_IMAGES:
        raise ValueError(f'每条反馈最多添加 {MAX_IMAGES} 张截图。')
    for image in images:
        _check_image(image)
    if images:
        record = dict(record, screenshots=[hashlib.sha256(data).hexdigest() for data in images])
    data = json.dumps(record, ensure_ascii=False).encode('utf-8')
    if len(data) > LIMIT // 2:
        raise ValueError('内容过长，请分条提交。')
    lines = _windows(_ENCRYPT, [data, *images], cert=_b64(PUBLIC_FILE.read_bytes()))
    sealed = [base64.b64decode(line, validate=True) for line in lines]
    if len(sealed) != 1 + len(images) or not all(sealed):
        raise ValueError('未能生成完整的反馈文件。')
    if not images:
        return sealed[0]
    # 一个文件原子提交，独立的加密段允许只读列表而不下载全部图片。
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_STORED) as bundle:
        for i, blob in enumerate(sealed):
            bundle.writestr(f'{i}.cms', blob)
    return stream.getvalue()


def _member(bundle, index, limit):
    info = bundle.getinfo(f'{index}.cms')
    if info.compress_type != zipfile.ZIP_STORED or not 0 < info.file_size <= limit:
        raise ValueError('反馈附件大小或格式异常')
    return bundle.read(info)


def _metadata(path):
    with path.open('rb') as stream:
        header = stream.read(4)
        stream.seek(0)
        if header == b'PK\x03\x04':
            if os.fstat(stream.fileno()).st_size > MAX_IMAGES * (IMAGE_LIMIT + 8192) + LIMIT + 4096:
                raise ValueError('反馈文件大小异常')
            with zipfile.ZipFile(stream) as bundle:
                count = len(bundle.infolist()) - 1
                if not 1 <= count <= MAX_IMAGES:
                    raise ValueError('截图数量异常')
                return _member(bundle, 0, LIMIT), count
        return stream.read(LIMIT + 1), 0


def _open_messages(data, metadata):
    return _windows(_DECRYPT, data, messages=metadata, cert=_b64(PUBLIC_FILE.read_bytes()),
                    key=_b64(ADMIN_FILE.read_bytes()))


def read_images(row):
    uid = row['feedback_id']
    if not ADMIN_FILE.is_file() or not re.fullmatch(r'[0-9a-f]{32}', uid):
        raise PermissionError('缺少反馈管理凭据或反馈编号无效。')
    hashes = row['screenshots']
    if not 1 <= len(hashes) <= MAX_IMAGES:
        raise ValueError('截图数量异常')
    with zipfile.ZipFile(ROOT / (uid + '.cms')) as bundle:
        blobs = [_member(bundle, i + 1, IMAGE_LIMIT + 8192) for i in range(len(hashes))]
    lines = _open_messages(blobs, [{'id': uid}] * len(blobs))
    images = []
    for line, digest in zip(lines, hashes, strict=True):
        if not line.startswith('0:'):
            raise ValueError('无法解密截图，请检查管理凭据。')
        data = base64.b64decode(line[2:], validate=True)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('截图校验失败，请重新读取反馈。')
        _check_image(data)
        images.append(data)
    return images


def _write_once(path, blob):
    """Windows 同目录改名，目标存在时禁止覆盖。重试只接受完全相同的文件。"""
    tmp = path.parent / (uuid.uuid4().hex + '.part')
    try:
        with tmp.open('xb') as f:
            f.write(blob)
        try:
            tmp.rename(path)
        except FileExistsError:
            if path.read_bytes() != blob:
                raise ValueError('反馈编号冲突，已保留待发送记录。')
    finally:
        tmp.unlink(missing_ok=True)


def has_pending():
    return OUTBOX.is_dir() and any(OUTBOX.glob('*.cms'))


def submit(record):
    row = {key: record[key] for key in FIELDS}
    if not record['allow_contact']:
        row['contact'] = ''
    images = record.get('images', ())
    if not row['content'].strip() and not images:
        raise ValueError('请填写内容或添加截图。')
    row['feedback_id'] = uuid.UUID(record['feedback_id']).hex
    blob = _seal(row, images)
    OUTBOX.mkdir(parents=True, exist_ok=True)
    _write_once(OUTBOX / (row['feedback_id'] + '.cms'), blob)
    return retry()


def retry():
    count = 0
    try:
        files = list(OUTBOX.glob('*.cms'))
        if files:
            ROOT.mkdir(exist_ok=True)
        for path in files:
            if not re.fullmatch(r'[0-9a-f]{32}', path.stem):
                raise ValueError('待发送文件名异常。')
            _write_once(ROOT / path.name, path.read_bytes())
            path.unlink(missing_ok=True)
            count += 1
    except (OSError, ValueError) as exc:
        return count, f'本机有待发送反馈，请检查网络和目录写入权限后点「补传」。{exc}'
    return count, ''


def read_all():
    if not ADMIN_FILE.is_file():
        raise PermissionError('本机没有反馈管理凭据。')
    files, blobs, metadata, bad = [], [], [], 0
    for path in ROOT.iterdir():
        if not re.fullmatch(r'[0-9a-f]{32}\.cms', path.name):
            continue
        try:
            data, count = _metadata(path)
            if not data or len(data) > LIMIT:
                raise ValueError('反馈文件大小异常')
            try:
                with path.with_suffix('.status').open('rb') as f:
                    status = f.read(4096)
                if not status or len(status) == 4096:
                    raise ValueError('处理状态文件异常')
            except FileNotFoundError:
                status = b''
            files.append((path, count))
            blobs.append(data)
            metadata.append(dict(state=_b64(status), id=path.stem))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            bad += 1
    lines = _open_messages(blobs, metadata)
    rows = []
    for (path, count), line in zip(files, lines, strict=True):
        try:
            index, content = line.split(':', 1)
            row = json.loads(base64.b64decode(content, validate=True))
            if (not isinstance(row, dict) or row.get('feedback_id') != path.stem
                    or not all(isinstance(row.get(k), str) for k in FIELDS)):
                raise ValueError('格式错误')
            if not 0 <= int(index) < len(STATES):
                raise ValueError('状态错误')
            hashes = row.setdefault('screenshots', [])
            if not isinstance(hashes, list) or len(hashes) != count:
                raise ValueError('反馈附件数量不符')
            row['status'] = STATES[int(index)]
            rows.append(row)
        except (OSError, ValueError, TypeError):
            bad += 1
    rows.sort(key=lambda r: r['created_at'], reverse=True)
    return rows, f' · {bad} 条无法读取，请检查文件和管理凭据' if bad else ''


def change_status(row, state):
    if not ADMIN_FILE.is_file() or state not in STATES or not re.fullmatch(r'[0-9a-f]{32}', row['feedback_id']):
        raise ValueError('管理凭据、反馈编号或处理状态无效。')
    path = ROOT / (row['feedback_id'] + '.cms')
    if not path.is_file():
        raise FileNotFoundError('该条反馈已移除，请刷新。')
    encoded, = _windows(_PROTECT_STATUS, id=path.stem, index=STATES.index(state))
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
        tmp = Path(f.name)
        f.write(base64.b64decode(encoded, validate=True))
    try:
        tmp.replace(path.with_suffix('.status'))
    finally:
        tmp.unlink(missing_ok=True)
    return read_all()
