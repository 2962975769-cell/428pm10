from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional
import logging
import json

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    User, Member, Vehicle, ParkingOrder, ParkingSpace, ParkingZone, PaymentTransaction
)
from app.utils.helpers import (
    generate_id, safe_json_loads, validate_phone, validate_email
)
from app.utils.encryption import hash_password, verify_password, mask_phone, mask_email

logger = logging.getLogger(__name__)

class UserService:
    MEMBER_LEVELS = {
        'bronze': {'name': '青铜会员', 'discount': Decimal('0.05'), 'points_multiplier': Decimal('1.0')},
        'silver': {'name': '白银会员', 'discount': Decimal('0.10'), 'points_multiplier': Decimal('1.2')},
        'gold': {'name': '黄金会员', 'discount': Decimal('0.15'), 'points_multiplier': Decimal('1.5')},
        'platinum': {'name': '铂金会员', 'discount': Decimal('0.20'), 'points_multiplier': Decimal('2.0')}
    }
    
    @staticmethod
    def register_user(
        phone: str,
        password: str = None,
        username: str = None,
        email: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'user': None
        }
        
        try:
            if not validate_phone(phone):
                result['error'] = '手机号码格式无效'
                logger.warning(f"Invalid phone format: {phone}")
                return result
            
            existing = User.query.filter_by(phone=phone).first()
            if existing:
                result['error'] = '该手机号已注册'
                logger.warning(f"Phone already registered: {phone}")
                return result
            
            if email and not validate_email(email):
                result['error'] = '邮箱格式无效'
                return result
            
            user = User(
                id=generate_id('U'),
                username=username or f'用户{phone[-4:]}',
                phone=phone,
                email=email,
                status='active',
                balance=Decimal('0'),
                created_at=datetime.utcnow()
            )
            
            if password:
                if len(password) < 6:
                    result['error'] = '密码长度至少为6位'
                    return result
                user.password_hash = hash_password(password)
            
            db.session.add(user)
            
            try:
                db.session.commit()
                result['success'] = True
                result['user'] = {
                    'id': user.id,
                    'username': user.username,
                    'phone': mask_phone(user.phone),
                    'email': mask_email(user.email) if user.email else None,
                    'status': user.status
                }
                logger.info(f"User registered: {user.id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit user registration: {str(e)}")
                db.session.rollback()
                result['error'] = '注册失败，请稍后重试'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in register_user: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in register_user: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def authenticate_user(phone: str, password: str) -> Dict:
        result = {
            'success': False,
            'error': None,
            'user': None
        }
        
        try:
            if not validate_phone(phone):
                result['error'] = '手机号码格式无效'
                return result
            
            user = User.query.filter_by(phone=phone).first()
            
            if not user:
                result['error'] = '用户不存在'
                logger.warning(f"Authentication failed: user not found for phone {phone}")
                return result
            
            if user.status != 'active':
                result['error'] = '账户已被禁用'
                logger.warning(f"Authentication failed: user {user.id} is disabled")
                return result
            
            if not user.password_hash:
                result['error'] = '请先设置密码'
                return result
            
            if not verify_password(password, user.password_hash):
                result['error'] = '密码错误'
                logger.warning(f"Authentication failed: invalid password for user {user.id}")
                return result
            
            user.last_login = datetime.utcnow()
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
            
            member_info = None
            if user.member:
                member_info = {
                    'level': user.member.member_level,
                    'name': UserService.MEMBER_LEVELS.get(user.member.member_level, {}).get('name'),
                    'points': user.member.points
                }
            
            result['success'] = True
            result['user'] = {
                'id': user.id,
                'username': user.username,
                'phone': mask_phone(user.phone),
                'email': mask_email(user.email) if user.email else None,
                'balance': float(user.balance) if user.balance else 0,
                'is_member': user.member is not None,
                'member': member_info
            }
            
            logger.info(f"User authenticated: {user.id}")
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in authenticate_user: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in authenticate_user: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def become_member(
        user_id: str,
        member_level: str = 'bronze',
        duration_months: int = 12
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'member': None
        }
        
        try:
            if member_level not in UserService.MEMBER_LEVELS:
                result['error'] = f'无效的会员等级: {member_level}'
                return result
            
            user = User.query.filter_by(id=user_id).first()
            if not user:
                result['error'] = '用户不存在'
                return result
            
            if user.member and user.member.status == 'active':
                result['error'] = '用户已经是会员'
                return result
            
            now = datetime.utcnow()
            
            from app.utils.helpers import add_months
            expire_date = add_months(now, duration_months).date()
            
            member = Member(
                id=generate_id('M'),
                user_id=user_id,
                member_level=member_level,
                points=0,
                join_date=now.date(),
                expire_date=expire_date,
                status='active'
            )
            
            db.session.add(member)
            
            try:
                db.session.commit()
                result['success'] = True
                result['member'] = {
                    'id': member.id,
                    'level': member.member_level,
                    'name': UserService.MEMBER_LEVELS[member_level]['name'],
                    'discount_rate': float(UserService.MEMBER_LEVELS[member_level]['discount']),
                    'join_date': member.join_date.isoformat(),
                    'expire_date': member.expire_date.isoformat()
                }
                logger.info(f"User {user_id} became {member_level} member")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit member registration: {str(e)}")
                db.session.rollback()
                result['error'] = '开通会员失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in become_member: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in become_member: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def get_member_discount(user_id: str, base_amount: Decimal) -> Dict:
        result = {
            'is_member': False,
            'member_level': None,
            'discount_rate': Decimal('0'),
            'base_amount': base_amount,
            'discount_amount': Decimal('0'),
            'final_amount': base_amount
        }
        
        try:
            if not user_id:
                return result
            
            member = Member.query.filter_by(
                user_id=user_id,
                status='active'
            ).first()
            
            if not member:
                return result
            
            level_config = UserService.MEMBER_LEVELS.get(member.member_level, {})
            discount_rate = level_config.get('discount', Decimal('0'))
            
            discount_amount = base_amount * discount_rate
            discount_amount = discount_amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            final_amount = max(Decimal('0'), base_amount - discount_amount)
            final_amount = final_amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            result.update({
                'is_member': True,
                'member_level': member.member_level,
                'member_name': level_config.get('name'),
                'discount_rate': float(discount_rate),
                'discount_amount': float(discount_amount),
                'final_amount': float(final_amount)
            })
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_member_discount: {str(e)}")
            return result
        except Exception as e:
            logger.error(f"Unexpected error in get_member_discount: {str(e)}")
            return result
    
    @staticmethod
    def add_vehicle(
        user_id: str,
        plate_number: str,
        vehicle_type: str = 'car',
        brand: str = None,
        model: str = None,
        color: str = None,
        is_default: bool = False
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'vehicle': None
        }
        
        try:
            from app.utils.plate_recognition import validate_plate, normalize_plate
            
            plate_normalized = normalize_plate(plate_number)
            is_valid, issues = validate_plate(plate_normalized)
            
            if not is_valid:
                result['error'] = '车牌格式无效'
                result['issues'] = issues
                return result
            
            user = User.query.filter_by(id=user_id).first()
            if not user:
                result['error'] = '用户不存在'
                return result
            
            existing = Vehicle.query.filter_by(plate_number=plate_normalized).first()
            if existing:
                result['error'] = '该车辆已被绑定'
                return result
            
            if is_default:
                Vehicle.query.filter_by(
                    user_id=user_id,
                    is_default=True
                ).update({'is_default': False})
            
            vehicle = Vehicle(
                id=generate_id('V'),
                user_id=user_id,
                plate_number=plate_normalized,
                vehicle_type=vehicle_type,
                brand=brand,
                model=model,
                color=color,
                is_default=is_default,
                created_at=datetime.utcnow()
            )
            
            db.session.add(vehicle)
            
            try:
                db.session.commit()
                result['success'] = True
                result['vehicle'] = {
                    'id': vehicle.id,
                    'plate_number': vehicle.plate_number,
                    'vehicle_type': vehicle.vehicle_type,
                    'brand': vehicle.brand,
                    'model': vehicle.model,
                    'color': vehicle.color,
                    'is_default': vehicle.is_default
                }
                logger.info(f"Vehicle added: {vehicle.id} for user {user_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit vehicle addition: {str(e)}")
                db.session.rollback()
                result['error'] = '添加车辆失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in add_vehicle: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in add_vehicle: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def find_vehicle(plate_number: str, lot_id: str = None) -> Dict:
        result = {
            'found': False,
            'message': None,
            'vehicle': None
        }
        
        try:
            from app.utils.plate_recognition import normalize_plate
            plate_normalized = normalize_plate(plate_number)
            
            cache_key = f'vehicle:location:{plate_normalized}'
            if lot_id:
                cache_key = f'{cache_key}:{lot_id}'
            
            try:
                cached = redis_client.get(cache_key)
                if cached:
                    cached_data = safe_json_loads(cached)
                    if cached_data.get('found'):
                        return cached_data
            except RedisError as e:
                logger.warning(f"Redis cache error in find_vehicle: {str(e)}")
            
            query = ParkingOrder.query.filter_by(
                plate_number=plate_normalized,
                status='active'
            )
            
            if lot_id:
                query = query.filter_by(lot_id=lot_id)
            
            order = query.order_by(ParkingOrder.entry_time.desc()).first()
            
            if not order:
                result['found'] = False
                result['message'] = '未找到该车辆'
                
                try:
                    redis_client.setex(cache_key, 60, json.dumps(result, default=str))
                except RedisError:
                    pass
                
                return result
            
            space = None
            zone = None
            
            if order.space_id:
                space = ParkingSpace.query.filter_by(id=order.space_id).first()
                if space and space.zone_id:
                    zone = ParkingZone.query.filter_by(id=space.zone_id).first()
            
            result['found'] = True
            result['order_id'] = order.id
            result['plate_number'] = order.plate_number
            result['lot_id'] = order.lot_id
            result['zone_id'] = order.zone_id
            result['space_id'] = order.space_id
            result['space_number'] = space.space_number if space else None
            result['zone_name'] = zone.name if zone else None
            result['zone_level'] = zone.level if zone else None
            result['entry_time'] = order.entry_time.isoformat() if order.entry_time else None
            
            if order.entry_time:
                duration = (datetime.utcnow() - order.entry_time).total_seconds() / 60
                result['current_duration_minutes'] = int(duration)
            
            try:
                redis_client.setex(cache_key, 30, json.dumps(result, default=str))
            except RedisError:
                pass
            
            logger.info(f"Vehicle found: {plate_normalized} in lot {order.lot_id}")
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in find_vehicle: {str(e)}")
            result['found'] = False
            result['message'] = '查询失败，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in find_vehicle: {str(e)}")
            result['found'] = False
            result['message'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def get_user_vehicles(user_id: str) -> List[Dict]:
        try:
            vehicles = Vehicle.query.filter_by(
                user_id=user_id
            ).order_by(Vehicle.is_default.desc(), Vehicle.created_at.desc()).all()
            
            return [
                {
                    'id': v.id,
                    'plate_number': v.plate_number,
                    'vehicle_type': v.vehicle_type,
                    'brand': v.brand,
                    'model': v.model,
                    'color': v.color,
                    'is_default': v.is_default,
                    'created_at': v.created_at.isoformat() if v.created_at else None
                }
                for v in vehicles
            ]
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_user_vehicles: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in get_user_vehicles: {str(e)}")
            return []
    
    @staticmethod
    def get_parking_history(user_id: str, limit: int = 20, offset: int = 0) -> Dict:
        result = {
            'success': False,
            'error': None,
            'orders': [],
            'total': 0
        }
        
        try:
            query = ParkingOrder.query.filter_by(user_id=user_id)
            
            total = query.count()
            
            orders = query.order_by(
                ParkingOrder.entry_time.desc()
            ).limit(limit).offset(offset).all()
            
            result['success'] = True
            result['total'] = total
            result['orders'] = [
                {
                    'id': o.id,
                    'plate_number': o.plate_number,
                    'lot_id': o.lot_id,
                    'entry_time': o.entry_time.isoformat() if o.entry_time else None,
                    'exit_time': o.exit_time.isoformat() if o.exit_time else None,
                    'duration_minutes': o.duration_minutes,
                    'total_amount': float(o.total_amount) if o.total_amount else None,
                    'status': o.status,
                    'pre_paid': o.pre_paid
                }
                for o in orders
            ]
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_parking_history: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in get_parking_history: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
