"""
TLS şifrelemesi için otomatik sertifika üreten ve yöneten modül.
"""

import datetime
from pathlib import Path
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from utils.logger import logger

CERT_DIR = Path("certs")
CERT_FILE = CERT_DIR / "cert.pem"
KEY_FILE = CERT_DIR / "key.pem"

def generate_self_signed_cert() -> None:
    """Yoksa yeni bir RSA anahtarı ve self-signed sertifika oluşturur."""
    if CERT_FILE.exists() and KEY_FILE.exists():
        return

    CERT_DIR.mkdir(exist_ok=True)
    logger.info("Yeni TLS sertifikası ve anahtarı oluşturuluyor...")

    # Özel Anahtar (Private Key) oluştur
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    # Sertifika detayları
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NetShare Local"),
        x509.NameAttribute(NameOID.COMMON_NAME, "netshare.local"),
    ])

    cert = x509.CertificateBuilder().subject_name(
        subject
    ).issuer_name(
        issuer
    ).public_key(
        private_key.public_key()
    ).serial_number(
        x509.random_serial_number()
    ).not_valid_before(
        datetime.datetime.now(datetime.timezone.utc)
    ).not_valid_after(
        # 10 Yıl geçerli
        datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3650)
    ).sign(private_key, hashes.SHA256())

    # Dosyalara yaz
    with open(KEY_FILE, "wb") as f:
        f.write(private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))

    with open(CERT_FILE, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))

    logger.info("TLS Sertifikaları başarıyla oluşturuldu.")

def get_cert_paths() -> tuple[Path, Path]:
    """Sertifika ve anahtar dosya yollarını döndürür."""
    generate_self_signed_cert()
    return CERT_FILE, KEY_FILE