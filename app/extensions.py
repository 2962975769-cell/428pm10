from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from redis import Redis, ConnectionPool
import logging
import os
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["200 per minute"]
)

redis_client: Optional[Redis] = None
redis_pool: Optional[ConnectionPool] = None


def init_redis(app) -> Optional[Redis]:
    global redis_client, redis_pool
    
    redis_url = app.config.get('REDIS_URL', 'redis://localhost:6379/0')
    
    try:
        parsed_url = urlparse(redis_url)
        
        pool_kwargs = {
            'host': parsed_url.hostname or 'localhost',
            'port': parsed_url.port or 6379,
            'db': int(parsed_url.path.strip('/')) if parsed_url.path else 0,
            'decode_responses': False,
            'socket_connect_timeout': app.config.get('REDIS_SOCKET_CONNECT_TIMEOUT', 2),
            'socket_timeout': app.config.get('REDIS_SOCKET_TIMEOUT', 5),
            'health_check_interval': app.config.get('REDIS_HEALTH_CHECK_INTERVAL', 30),
            'max_connections': app.config.get('REDIS_POOL_SIZE', 20),
        }
        
        if parsed_url.password:
            pool_kwargs['password'] = parsed_url.password
        
        redis_pool = ConnectionPool(**pool_kwargs)
        
        redis_client = Redis(
            connection_pool=redis_pool,
            retry_on_timeout=app.config.get('REDIS_RETRY_ON_TIMEOUT', True)
        )
        
        redis_client.ping()
        
        app.logger.info('Redis connection established successfully')
        return redis_client
        
    except Exception as e:
        app.logger.error(f'Failed to initialize Redis: {str(e)}')
        app.logger.warning('Redis is not available. Some features may be disabled.')
        return None


def get_redis_client() -> Optional[Redis]:
    return redis_client


def is_redis_available() -> bool:
    if redis_client is None:
        return False
    try:
        redis_client.ping()
        return True
    except Exception:
        return False


def redis_setex(key: str, value: str, ttl: int) -> bool:
    if not is_redis_available():
        logger.warning('Redis not available, skipping setex')
        return False
    try:
        redis_client.setex(key, ttl, value)
        return True
    except Exception as e:
        logger.error(f'Redis setex failed: {str(e)}')
        return False


def redis_get(key: str) -> Optional[str]:
    if not is_redis_available():
        logger.warning('Redis not available, skipping get')
        return None
    try:
        value = redis_client.get(key)
        return value.decode('utf-8') if value else None
    except Exception as e:
        logger.error(f'Redis get failed: {str(e)}')
        return None


def redis_delete(key: str) -> bool:
    if not is_redis_available():
        logger.warning('Redis not available, skipping delete')
        return False
    try:
        redis_client.delete(key)
        return True
    except Exception as e:
        logger.error(f'Redis delete failed: {str(e)}')
        return False


def redis_exists(key: str) -> bool:
    if not is_redis_available():
        return False
    try:
        return redis_client.exists(key) > 0
    except Exception as e:
        logger.error(f'Redis exists failed: {str(e)}')
        return False


def redis_incr(key: str, amount: int = 1) -> Optional[int]:
    if not is_redis_available():
        return None
    try:
        return redis_client.incr(key, amount)
    except Exception as e:
        logger.error(f'Redis incr failed: {str(e)}')
        return None


def redis_expire(key: str, ttl: int) -> bool:
    if not is_redis_available():
        return False
    try:
        redis_client.expire(key, ttl)
        return True
    except Exception as e:
        logger.error(f'Redis expire failed: {str(e)}')
        return False


def redis_hset(key: str, mapping: dict) -> bool:
    if not is_redis_available():
        return False
    try:
        redis_client.hset(key, mapping=mapping)
        return True
    except Exception as e:
        logger.error(f'Redis hset failed: {str(e)}')
        return False


def redis_hgetall(key: str) -> Optional[dict]:
    if not is_redis_available():
        return None
    try:
        data = redis_client.hgetall(key)
        if not data:
            return None
        return {k.decode('utf-8'): v.decode('utf-8') for k, v in data.items()}
    except Exception as e:
        logger.error(f'Redis hgetall failed: {str(e)}')
        return None


def redis_sadd(key: str, *values) -> int:
    if not is_redis_available():
        return 0
    try:
        return redis_client.sadd(key, *values)
    except Exception as e:
        logger.error(f'Redis sadd failed: {str(e)}')
        return 0


def redis_smembers(key: str) -> set:
    if not is_redis_available():
        return set()
    try:
        members = redis_client.smembers(key)
        return {m.decode('utf-8') for m in members}
    except Exception as e:
        logger.error(f'Redis smembers failed: {str(e)}')
        return set()


def redis_srem(key: str, *values) -> int:
    if not is_redis_available():
        return 0
    try:
        return redis_client.srem(key, *values)
    except Exception as e:
        logger.error(f'Redis srem failed: {str(e)}')
        return 0


def redis_pipeline():
    if not is_redis_available():
        return None
    try:
        return redis_client.pipeline()
    except Exception as e:
        logger.error(f'Redis pipeline failed: {str(e)}')
        return None
