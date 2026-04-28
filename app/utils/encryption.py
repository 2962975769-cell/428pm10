import os
import base64
import logging
import re
from typing import Optional
from datetime import datetime, timedelta

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend
import bcrypt

logger = logging.getLogger(__name__)

_fernet_instance: Optional[Fernet] = None

def _get_fernet() -> Fernet:
    global _fernet_instance
    if _fernet_instance is None:
        encryption_key = os.environ.get('ENCRYPTION_KEY')
        if not encryption_key:
            salt = os.urandom(16)
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=100000,
                backend=default_backend()
            )
            password = os.environ.get('SECRET_KEY', 'default-secret-key-change-me').encode()
            key = base64.urlsafe_b64encode(kdf.derive(password))
        else:
            key = encryption_key.encode()
        _fernet_instance = Fernet(key)
    return _fernet_instance

def encrypt_data(data: str) -> str:
    if data is None:
        return None
    try:
        fernet = _get_fernet()
        encrypted = fernet.encrypt(data.encode('utf-8'))
        return base64.urlsafe_b64encode(encrypted).decode('utf-8')
    except Exception as e:
        logger.error(f"Encryption failed: {str(e)}")
        raise ValueError("数据加密失败") from e

def decrypt_data(encrypted_data: str) -> str:
    if encrypted_data is None:
        return None
    try:
        fernet = _get_fernet()
        decoded = base64.urlsafe_b64decode(encrypted_data.encode('utf-8'))
        decrypted = fernet.decrypt(decoded)
        return decrypted.decode('utf-8')
    except Exception as e:
        logger.error(f"Decryption failed: {str(e)}")
        raise ValueError("数据解密失败") from e

def hash_password(password: str) -> str:
    if not password or not isinstance(password, str):
        raise ValueError("密码不能为空且必须是字符串")
    
    if len(password) < 6:
        raise ValueError("密码长度至少为6位")
    
    try:
        password_bytes = password.encode('utf-8')
        salt = bcrypt.gensalt(rounds=12)
        hashed = bcrypt.hashpw(password_bytes, salt)
        return hashed.decode('utf-8')
    except Exception as e:
        logger.error(f"Password hashing failed: {str(e)}")
        raise ValueError("密码哈希失败") from e

def verify_password(password: str, hashed_password: str) -> bool:
    if not password or not hashed_password:
        return False
    
    try:
        password_bytes = password.encode('utf-8')
        hashed_bytes = hashed_password.encode('utf-8')
        return bcrypt.checkpw(password_bytes, hashed_bytes)
    except Exception as e:
        logger.error(f"Password verification failed: {str(e)}")
        return False

def mask_sensitive_data(data: str, mask_char: str = '*', show_start: int = 2, show_end: int = 2) -> str:
    if not data or len(data) <= show_start + show_end:
        return mask_char * len(data) if data else ''
    
    masked_length = len(data) - show_start - show_end
    return data[:show_start] + mask_char * masked_length + data[-show_end:]

def mask_phone(phone: str) -> str:
    if not phone:
        return ''
    phone = re.sub(r'\D', '', phone)
    if len(phone) < 7:
        return '*' * len(phone)
    if len(phone) == 11:
        return phone[:3] + '****' + phone[-4:]
    return phone[:3] + '****' + phone[-4:]

def mask_email(email: str) -> str:
    if not email or '@' not in email:
        return mask_sensitive_data(email) if email else ''
    
    local, domain = email.rsplit('@', 1)
    masked_local = mask_sensitive_data(local, show_start=1, show_end=1)
    return f"{masked_local}@{domain}"

def mask_plate(plate: str) -> str:
    if not plate:
        return ''
    
    plate = plate.upper().strip()
    
    if len(plate) <= 4:
        return '*' * len(plate)
    
    if len(plate) == 7:
        return plate[:2] + '***' + plate[-2:]
    elif len(plate) == 8:
        return plate[:2] + '****' + plate[-2:]
    
    return plate[:2] + '*' * (len(plate) - 4) + plate[-2:]

def mask_id_card(id_card: str) -> str:
    if not id_card:
        return ''
    id_card = id_card.strip()
    if len(id_card) < 8:
        return '*' * len(id_card)
    if len(id_card) == 18:
        return id_card[:6] + '********' + id_card[-4:]
    return id_card[:4] + '*' * (len(id_card) - 8) + id_card[-4:]

def mask_bank_card(card: str) -> str:
    if not card:
        return ''
    card = re.sub(r'\D', '', card)
    if len(card) < 8:
        return '*' * len(card)
    return card[:4] + ' **** **** ' + card[-4:]

def generate_secure_token(length: int = 32) -> str:
    return base64.urlsafe_b64encode(os.urandom(length)).decode('utf-8').rstrip('=')
