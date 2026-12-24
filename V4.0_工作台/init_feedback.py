"""仅在管理电脑上首次初始化。私有凭据不进入源码或发行包。"""
from pathlib import Path
import base64
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / '源码'))
import feedback_store as store

_CREATE = r"""
$rsa = [Security.Cryptography.RSACng]::new(3072)
$req = [Security.Cryptography.X509Certificates.CertificateRequest]::new(
    'CN=WF Feedback', $rsa, [Security.Cryptography.HashAlgorithmName]::SHA256,
    [Security.Cryptography.RSASignaturePadding]::Pkcs1)
$now = [DateTimeOffset]::UtcNow
$cert = $req.CreateSelfSigned($now.AddDays(-1),$now.AddYears(10))
$pfx = $cert.Export([Security.Cryptography.X509Certificates.X509ContentType]::Pfx,'')
Write-Bytes ([Security.Cryptography.ProtectedData]::Protect($pfx,$null,'CurrentUser'))
Write-Bytes $cert.RawData
"""


def initialize():
    if store.PUBLIC_FILE.exists() or store.ADMIN_FILE.exists():
        raise FileExistsError('已有反馈配置，请勿重复初始化或覆盖原管理凭据。')
    private, public = store._windows(_CREATE)
    store.ADMIN_FILE.parent.mkdir(exist_ok=True, parents=True)
    store._write_once(store.ADMIN_FILE, base64.b64decode(private, validate=True))
    store._write_once(store.PUBLIC_FILE, base64.b64decode(public, validate=True))


if __name__ == '__main__':
    initialize()
