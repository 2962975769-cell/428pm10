from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from redis import Redis
import logging
from logging.handlers import RotatingFileHandler
import os
import traceback
from datetime import datetime
from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.config import Config, get_config
from app.extensions import db, migrate, jwt, limiter, init_redis


def create_app(config_class=None):
    if config_class is None:
        config_name = os.environ.get('FLASK_ENV', 'default')
        config_class = get_config(config_name)
    
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    config_class.init_app(app)
    
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    limiter.init_app(app)
    
    with app.app_context():
        init_redis(app)
    
    if not app.debug and not app.testing:
        if not os.path.exists('logs'):
            os.mkdir('logs')
        file_handler = RotatingFileHandler(
            app.config.get('LOG_FILE', 'logs/parking_system.log'),
            maxBytes=app.config.get('LOG_MAX_BYTES', 10485760),
            backupCount=app.config.get('LOG_BACKUP_COUNT', 10)
        )
        file_handler.setFormatter(logging.Formatter(
            app.config.get('LOG_FORMAT', '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]')
        ))
        log_level = getattr(logging, app.config.get('LOG_LEVEL', 'INFO'))
        file_handler.setLevel(log_level)
        app.logger.addHandler(file_handler)
        app.logger.setLevel(log_level)
        app.logger.info('Parking System startup')
    
    register_error_handlers(app)
    
    from app.api.v1 import api_bp
    app.register_blueprint(api_bp, url_prefix='/api/v1')
    
    from app.api.admin import admin_bp
    app.register_blueprint(admin_bp, url_prefix='/api/admin')
    
    @app.route('/')
    def index():
        return jsonify({
            'name': 'Smart Parking System API',
            'version': '1.0.0',
            'status': 'running',
            'timestamp': datetime.utcnow().isoformat()
        })
    
    @app.route('/health')
    def health_check():
        health_status = {
            'status': 'healthy',
            'timestamp': datetime.utcnow().isoformat(),
            'components': {}
        }
        
        try:
            from app.models import SystemLog
            SystemLog.query.limit(1).all()
            health_status['components']['database'] = 'healthy'
        except Exception as e:
            health_status['components']['database'] = 'unhealthy'
            health_status['status'] = 'degraded'
            app.logger.error(f'Database health check failed: {str(e)}')
        
        try:
            from app.extensions import is_redis_available
            if is_redis_available():
                health_status['components']['redis'] = 'healthy'
            else:
                health_status['components']['redis'] = 'unhealthy'
                health_status['status'] = 'degraded'
        except Exception as e:
            health_status['components']['redis'] = 'unhealthy'
            health_status['status'] = 'degraded'
            app.logger.error(f'Redis health check failed: {str(e)}')
        
        return jsonify(health_status), 200 if health_status['status'] == 'healthy' else 503
    
    @app.after_request
    def after_request(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        return response
    
    return app


def register_error_handlers(app):
    @app.errorhandler(400)
    def bad_request_error(error):
        app.logger.warning(f'400 Bad Request: {request.path}, error: {str(error)}')
        return jsonify({
            'error': 'Bad Request',
            'message': '请求参数无效',
            'status': 'failed'
        }), 400
    
    @app.errorhandler(401)
    def unauthorized_error(error):
        app.logger.warning(f'401 Unauthorized: {request.path}')
        return jsonify({
            'error': 'Unauthorized',
            'message': '未授权访问，请先登录',
            'status': 'failed'
        }), 401
    
    @app.errorhandler(403)
    def forbidden_error(error):
        app.logger.warning(f'403 Forbidden: {request.path}')
        return jsonify({
            'error': 'Forbidden',
            'message': '没有权限访问此资源',
            'status': 'failed'
        }), 403
    
    @app.errorhandler(404)
    def not_found_error(error):
        app.logger.warning(f'404 Not Found: {request.path}')
        return jsonify({
            'error': 'Not Found',
            'message': '请求的资源不存在',
            'status': 'failed'
        }), 404
    
    @app.errorhandler(405)
    def method_not_allowed_error(error):
        app.logger.warning(f'405 Method Not Allowed: {request.path}')
        return jsonify({
            'error': 'Method Not Allowed',
            'message': '请求方法不允许',
            'status': 'failed'
        }), 405
    
    @app.errorhandler(429)
    def rate_limit_exceeded(error):
        app.logger.warning(f'429 Rate Limit Exceeded: {request.path}, IP: {get_remote_address()}')
        return jsonify({
            'error': 'Too Many Requests',
            'message': '请求过于频繁，请稍后重试',
            'retry_after': int(error.description.split()[-1]) if 'Retry-After' in error.description else 60,
            'status': 'failed'
        }), 429
    
    @app.errorhandler(500)
    def internal_server_error(error):
        app.logger.error(f'500 Internal Server Error: {request.path}, error: {str(error)}')
        app.logger.error(traceback.format_exc())
        
        return jsonify({
            'error': 'Internal Server Error',
            'message': '服务器内部错误，请稍后重试',
            'status': 'failed'
        }), 500
    
    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(error):
        app.logger.error(f'Database Error: {str(error)}')
        app.logger.error(traceback.format_exc())
        
        try:
            db.session.rollback()
        except:
            pass
        
        return jsonify({
            'error': 'Database Error',
            'message': '数据库操作失败，请稍后重试',
            'status': 'failed'
        }), 500
    
    @app.errorhandler(RedisError)
    def handle_redis_error(error):
        app.logger.error(f'Redis Error: {str(error)}')
        app.logger.error(traceback.format_exc())
        
        return jsonify({
            'error': 'Cache Error',
            'message': '缓存服务暂时不可用',
            'status': 'failed'
        }), 500
    
    @app.errorhandler(ValueError)
    def handle_value_error(error):
        app.logger.warning(f'ValueError: {str(error)}')
        
        return jsonify({
            'error': 'Invalid Value',
            'message': '输入值无效',
            'status': 'failed'
        }), 400
    
    @app.errorhandler(TypeError)
    def handle_type_error(error):
        app.logger.error(f'TypeError: {str(error)}')
        app.logger.error(traceback.format_exc())
        
        return jsonify({
            'error': 'Type Error',
            'message': '数据类型错误',
            'status': 'failed'
        }), 400
    
    @app.errorhandler(Exception)
    def handle_unhandled_exception(error):
        app.logger.critical(f'Unhandled Exception: {str(error)}')
        app.logger.critical(traceback.format_exc())
        
        return jsonify({
            'error': 'Unexpected Error',
            'message': '发生意外错误，请联系管理员',
            'status': 'failed'
        }), 500
    
    @jwt.user_lookup_error_loader
    def user_lookup_error_handler(_):
        return jsonify({
            'error': 'Invalid Token',
            'message': '无效的用户令牌',
            'status': 'failed'
        }), 401
    
    @jwt.invalid_token_loader
    def invalid_token_callback(error):
        app.logger.warning(f'Invalid token: {str(error)}')
        return jsonify({
            'error': 'Invalid Token',
            'message': '令牌无效或已篡改',
            'status': 'failed'
        }), 422
    
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        app.logger.warning('Token expired')
        return jsonify({
            'error': 'Token Expired',
            'message': '令牌已过期，请重新登录',
            'status': 'failed'
        }), 401
    
    @jwt.unauthorized_loader
    def unauthorized_callback(error):
        app.logger.warning(f'Unauthorized access: {str(error)}')
        return jsonify({
            'error': 'Missing Token',
            'message': '缺少访问令牌',
            'status': 'failed'
        }), 401
