import os
from datetime import timedelta
from typing import Dict, Any, Optional

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'parking-system-dev-secret-key-change-in-production'
    
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///parking_system.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = os.environ.get('SQLALCHEMY_ECHO', 'false').lower() == 'true'
    SQLALCHEMY_POOL_SIZE = int(os.environ.get('SQLALCHEMY_POOL_SIZE', '10'))
    SQLALCHEMY_POOL_RECYCLE = int(os.environ.get('SQLALCHEMY_POOL_RECYCLE', '3600'))
    SQLALCHEMY_POOL_PRE_PING = True
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 3600,
    }
    
    REDIS_URL = os.environ.get('REDIS_URL') or 'redis://localhost:6379/0'
    REDIS_POOL_SIZE = int(os.environ.get('REDIS_POOL_SIZE', '20'))
    REDIS_SOCKET_TIMEOUT = int(os.environ.get('REDIS_SOCKET_TIMEOUT', '5'))
    REDIS_SOCKET_CONNECT_TIMEOUT = int(os.environ.get('REDIS_SOCKET_CONNECT_TIMEOUT', '2'))
    REDIS_RETRY_ON_TIMEOUT = True
    REDIS_HEALTH_CHECK_INTERVAL = int(os.environ.get('REDIS_HEALTH_CHECK_INTERVAL', '30'))
    
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or SECRET_KEY
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        minutes=int(os.environ.get('JWT_ACCESS_EXPIRES_MINUTES', '15'))
    )
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(
        days=int(os.environ.get('JWT_REFRESH_EXPIRES_DAYS', '30'))
    )
    JWT_TOKEN_LOCATION = ['headers', 'cookies']
    JWT_COOKIE_SECURE = os.environ.get('JWT_COOKIE_SECURE', 'true').lower() == 'true'
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_ACCESS_COOKIE_PATH = '/'
    JWT_REFRESH_COOKIE_PATH = '/api/v1/auth/refresh'
    
    RATELIMIT_STORAGE_URI = REDIS_URL
    RATELIMIT_STORAGE_OPTIONS = {
        'socket_connect_timeout': 2,
        'socket_timeout': 5,
    }
    RATELIMIT_DEFAULT = os.environ.get('RATELIMIT_DEFAULT', '200 per minute')
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_STRATEGY = 'fixed-window-elastic-expiry'
    
    ENCRYPTION_KEY = os.environ.get('ENCRYPTION_KEY') or \
        os.urandom(32).hex()
    
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
    LOG_FILE = os.environ.get('LOG_FILE', 'logs/parking_system.log')
    LOG_MAX_BYTES = int(os.environ.get('LOG_MAX_BYTES', '10485760'))
    LOG_BACKUP_COUNT = int(os.environ.get('LOG_BACKUP_COUNT', '10'))
    LOG_FORMAT = '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
    
    PARKING_FREE_DURATION_MINUTES = int(os.environ.get('PARKING_FREE_DURATION', '30'))
    PARKING_MIN_CHARGE_HOURS = int(os.environ.get('PARKING_MIN_CHARGE_HOURS', '1'))
    PARKING_DAILY_CAP = float(os.environ.get('PARKING_DAILY_CAP', '100.0'))
    PARKING_PEAK_MULTIPLIER = float(os.environ.get('PARKING_PEAK_MULTIPLIER', '1.5'))
    
    PEAK_HOURS_START = os.environ.get('PEAK_HOURS_START', '07:00')
    PEAK_HOURS_END = os.environ.get('PEAK_HOURS_END', '09:00')
    PEAK_HOURS_EVENING_START = os.environ.get('PEAK_HOURS_EVENING_START', '17:00')
    PEAK_HOURS_EVENING_END = os.environ.get('PEAK_HOURS_EVENING_END', '19:00')
    
    PLATE_RECOGNITION_MIN_CONFIDENCE = float(
        os.environ.get('PLATE_RECOGNITION_MIN_CONFIDENCE', '0.7')
    )
    PLATE_SIMILARITY_THRESHOLD = float(
        os.environ.get('PLATE_SIMILARITY_THRESHOLD', '0.85')
    )
    
    BLACKLIST_DEFAULT_DAYS = int(os.environ.get('BLACKLIST_DEFAULT_DAYS', '30'))
    BLACKLIST_MAX_LEVEL = int(os.environ.get('BLACKLIST_MAX_LEVEL', '3'))
    
    RECOVERY_LEVEL_1_DAYS = int(os.environ.get('RECOVERY_LEVEL_1_DAYS', '3'))
    RECOVERY_LEVEL_2_DAYS = int(os.environ.get('RECOVERY_LEVEL_2_DAYS', '7'))
    RECOVERY_LEVEL_3_DAYS = int(os.environ.get('RECOVERY_LEVEL_3_DAYS', '30'))
    
    RECONCILIATION_DAILY_TIME = os.environ.get('RECONCILIATION_DAILY_TIME', '02:00')
    RECONCILIATION_THRESHOLD_ALERT = float(
        os.environ.get('RECONCILIATION_THRESHOLD_ALERT', '0.3')
    )
    
    DISASTER_RECOVERY_BACKUP_INTERVAL_HOURS = int(
        os.environ.get('DISASTER_RECOVERY_BACKUP_INTERVAL', '24')
    )
    DISASTER_RECOVERY_RETENTION_DAYS = int(
        os.environ.get('DISASTER_RECOVERY_RETENTION_DAYS', '30')
    )
    DISASTER_RECOVERY_MAX_BACKUPS = int(
        os.environ.get('DISASTER_RECOVERY_MAX_BACKUPS', '10')
    )
    
    CACHE_DEFAULT_TTL = int(os.environ.get('CACHE_DEFAULT_TTL', '300'))
    CACHE_SHORT_TTL = int(os.environ.get('CACHE_SHORT_TTL', '60'))
    CACHE_LONG_TTL = int(os.environ.get('CACHE_LONG_TTL', '86400'))
    CACHE_KEY_PREFIX = os.environ.get('CACHE_KEY_PREFIX', 'parking:')
    
    SENTRY_DSN = os.environ.get('SENTRY_DSN')
    SENTRY_ENVIRONMENT = os.environ.get('SENTRY_ENVIRONMENT', 'development')
    SENTRY_TRACES_SAMPLE_RATE = float(
        os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0.1')
    )
    
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH', '16777216'))
    
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = timedelta(days=1)
    
    PASSWORD_MIN_LENGTH = int(os.environ.get('PASSWORD_MIN_LENGTH', '8'))
    PASSWORD_REQUIRE_UPPERCASE = os.environ.get('PASSWORD_REQUIRE_UPPERCASE', 'true').lower() == 'true'
    PASSWORD_REQUIRE_LOWERCASE = os.environ.get('PASSWORD_REQUIRE_LOWERCASE', 'true').lower() == 'true'
    PASSWORD_REQUIRE_DIGITS = os.environ.get('PASSWORD_REQUIRE_DIGITS', 'true').lower() == 'true'
    PASSWORD_REQUIRE_SPECIAL = os.environ.get('PASSWORD_REQUIRE_SPECIAL', 'true').lower() == 'true'
    
    MEMBER_DISCOUNT_BRONZE = float(os.environ.get('MEMBER_DISCOUNT_BRONZE', '0.95'))
    MEMBER_DISCOUNT_SILVER = float(os.environ.get('MEMBER_DISCOUNT_SILVER', '0.90'))
    MEMBER_DISCOUNT_GOLD = float(os.environ.get('MEMBER_DISCOUNT_GOLD', '0.85'))
    MEMBER_DISCOUNT_PLATINUM = float(os.environ.get('MEMBER_DISCOUNT_PLATINUM', '0.80'))
    
    PAYMENT_METHODS = [
        'wechat', 'alipay', 'unionpay', 'etc', 
        'cash', 'balance', 'automatic'
    ]
    
    INVOICE_TAX_RATE = float(os.environ.get('INVOICE_TAX_RATE', '0.06'))
    
    @staticmethod
    def init_app(app):
        pass


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_ECHO = True
    RATELIMIT_DEFAULT = '1000 per minute'
    JWT_COOKIE_SECURE = False
    SESSION_COOKIE_SECURE = False
    LOG_LEVEL = 'DEBUG'


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    RATELIMIT_ENABLED = False
    WTF_CSRF_ENABLED = False
    JWT_COOKIE_SECURE = False
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    @classmethod
    def init_app(cls, app):
        Config.init_app(app)
        
        import logging
        from logging.handlers import RotatingFileHandler
        import os
        
        if not os.path.exists('logs'):
            os.mkdir('logs')
        
        file_handler = RotatingFileHandler(
            app.config['LOG_FILE'],
            maxBytes=app.config['LOG_MAX_BYTES'],
            backupCount=app.config['LOG_BACKUP_COUNT']
        )
        file_handler.setFormatter(logging.Formatter(
            app.config['LOG_FORMAT']
        ))
        file_handler.setLevel(getattr(logging, app.config['LOG_LEVEL']))
        
        app.logger.addHandler(file_handler)
        app.logger.setLevel(getattr(logging, app.config['LOG_LEVEL']))
        
        sentry_dsn = app.config.get('SENTRY_DSN')
        if sentry_dsn:
            try:
                import sentry_sdk
                from sentry_sdk.integrations.flask import FlaskIntegration
                
                sentry_sdk.init(
                    dsn=sentry_dsn,
                    integrations=[FlaskIntegration()],
                    environment=app.config['SENTRY_ENVIRONMENT'],
                    traces_sample_rate=app.config['SENTRY_TRACES_SAMPLE_RATE'],
                )
                app.logger.info('Sentry initialized successfully')
            except ImportError:
                app.logger.warning('Sentry SDK not installed, skipping initialization')
            except Exception as e:
                app.logger.warning(f'Failed to initialize Sentry: {str(e)}')


config_by_name = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}


def get_config(config_name: Optional[str] = None) -> type:
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'default')
    
    return config_by_name.get(config_name, DevelopmentConfig)
