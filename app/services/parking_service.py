from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
import json
import logging

from app.extensions import db, redis_client
from app.models import (
    User, Member, ParkingOrder, Vehicle, ParkingSpace, PaymentTransaction
)
from app.utils.helpers import generate_id
from app.utils.encryption import hash_password, verify_password

logger = logging.getLogger(__name__)

class UserService:
    MEMBER_DISCOUNT_TIERS = {
        'bronze': 0.05,
        'silver': 0.10,
        'gold': 0.15,
        'platinum': 0.20
    }
    
    @staticmethod
    def register_user(user_data: Dict) -> Dict:
        existing = User.query.filter_by(phone=user_data.get('phone')).first()
        if existing:
            return {'error': 'Phone number already registered', 'status': 'failed'}
        
        user = User(
            id=generate_id('U'),
            username=user_data.get('username'),
            phone=user_data.get('phone'),
            email=user_data.get('email'),
            status='active'
        )
        
        if user_data.get('password'):
            user.password_hash = hash_password(user_data['password'])
        
        db.session.add(user)
        db.session.commit()
        
        logger.info(f'User registered: {user.id}')
        
        return {
            'status': 'success',
            'user_id': user.id,
            'username': user.username,
            'phone': user.phone
        }
    
    @staticmethod
    def authenticate_user(phone: str, password: str) -> Dict:
        user = User.query.filter_by(phone=phone).first()
        
        if not user or not verify_password(password, user.password_hash):
            return {'error': 'Invalid credentials', 'status': 'failed'}
        
        if user.status != 'active':
            return {'error': 'Account is not active', 'status': 'failed'}
        
        user.last_login = datetime.utcnow()
        db.session.commit()
        
        return {
            'status': 'success',
            'user_id': user.id,
            'username': user.username,
            'phone': user.phone,
            'is_member': user.member is not None
        }
    
    @staticmethod
    def become_member(user_id: str, member_plan: str = 'bronze') -> Dict:
        user = User.query.get(user_id)
        if not user:
            return {'error': 'User not found', 'status': 'failed'}
        
        if user.member:
            return {'error': 'User is already a member', 'status': 'failed'}
        
        now = datetime.utcnow()
        expire_date = now.replace(year=now.year + 1)
        
        member = Member(
            id=generate_id('M'),
            user_id=user_id,
            member_level=member_plan,
            points=0,
            join_date=now.date(),
            expire_date=expire_date.date(),
            status='active'
        )
        
        db.session.add(member)
        db.session.commit()
        
        logger.info(f'User {user_id} became {member_plan} member')
        
        return {
            'status': 'success',
            'member_id': member.id,
            'member_level': member.member_level,
            'discount_rate': UserService.MEMBER_DISCOUNT_TIERS.get(member_plan, 0),
            'expire_date': expire_date.isoformat()
        }
    
    @staticmethod
    def get_member_discount(user_id: str, base_amount: Decimal) -> Dict:
        user = User.query.get(user_id)
        if not user or not user.member:
            return {
                'is_member': False,
                'discount_amount': Decimal('0'),
                'final_amount': base_amount
            }
        
        member = user.member
        discount_rate = UserService.MEMBER_DISCOUNT_TIERS.get(member.member_level, 0)
        discount_amount = base_amount * Decimal(str(discount_rate))
        final_amount = base_amount - discount_amount
        
        return {
            'is_member': True,
            'member_level': member.member_level,
            'discount_rate': discount_rate,
            'base_amount': float(base_amount),
            'discount_amount': float(discount_amount),
            'final_amount': float(final_amount)
        }
    
    @staticmethod
    def pre_pay_order(order_id: str, user_id: str, payment_method: str) -> Dict:
        order = ParkingOrder.query.get(order_id)
        if not order:
            return {'error': 'Order not found', 'status': 'failed'}
        
        if order.status != 'active':
            return {'error': 'Order is not active', 'status': 'failed'}
        
        if order.pre_paid:
            return {'error': 'Order already pre-paid', 'status': 'failed'}
        
        from app.services.billing_service import BillingService
        billing_result = BillingService.calculate_parking_fee(
            order_id,
            user_id=user_id
        )
        
        if billing_result.get('error'):
            return billing_result
        
        final_amount = billing_result['final_amount']
        
        transaction = PaymentTransaction(
            id=generate_id('PT'),
            order_id=order_id,
            user_id=user_id,
            payment_method=payment_method,
            amount=billing_result['base_amount'],
            discount_amount=billing_result.get('discount_amount', 0),
            final_amount=final_amount,
            status='pending',
            expired_at=datetime.utcnow() + timedelta(minutes=15)
        )
        
        db.session.add(transaction)
        db.session.commit()
        
        return {
            'status': 'pending_payment',
            'transaction_id': transaction.id,
            'order_id': order_id,
            'amount': float(final_amount),
            'payment_method': payment_method,
            'expired_at': transaction.expired_at.isoformat(),
            'billing_details': billing_result
        }
    
    @staticmethod
    def find_vehicle(plate_number: str, lot_id: str = None) -> Dict:
        cache_key = f'vehicle_location:{plate_number}'
        cached = redis_client.get(cache_key)
        
        if cached:
            return json.loads(cached)
        
        query = ParkingOrder.query.filter_by(
            plate_number=plate_number.upper(),
            status='active'
        )
        
        if lot_id:
            query = query.filter_by(lot_id=lot_id)
        
        order = query.first()
        
        if not order:
            result = {'found': False, 'message': 'Vehicle not found in parking lot'}
        else:
            space = ParkingSpace.query.get(order.space_id) if order.space_id else None
            
            result = {
                'found': True,
                'order_id': order.id,
                'plate_number': order.plate_number,
                'lot_id': order.lot_id,
                'zone_id': order.zone_id,
                'space_number': space.space_number if space else None,
                'entry_time': order.entry_time.isoformat() if order.entry_time else None,
                'current_duration_minutes': (datetime.utcnow() - order.entry_time).total_seconds() / 60 if order.entry_time else 0
            }
            
            if space and space.zone:
                result['zone_name'] = space.zone.name
                result['level'] = space.zone.level
        
        redis_client.setex(cache_key, 60, json.dumps(result))
        
        return result
    
    @staticmethod
    def add_vehicle(user_id: str, vehicle_data: Dict) -> Dict:
        user = User.query.get(user_id)
        if not user:
            return {'error': 'User not found', 'status': 'failed'}
        
        plate_number = vehicle_data.get('plate_number', '').upper().replace(' ', '')
        
        existing = Vehicle.query.filter_by(plate_number=plate_number).first()
        if existing:
            return {'error': 'Vehicle already registered', 'status': 'failed'}
        
        vehicle = Vehicle(
            id=generate_id('V'),
            user_id=user_id,
            plate_number=plate_number,
            vehicle_type=vehicle_data.get('vehicle_type', 'car'),
            brand=vehicle_data.get('brand'),
            model=vehicle_data.get('model'),
            color=vehicle_data.get('color'),
            is_default=vehicle_data.get('is_default', False)
        )
        
        db.session.add(vehicle)
        db.session.commit()
        
        logger.info(f'Vehicle added: {vehicle.id} for user {user_id}')
        
        return {
            'status': 'success',
            'vehicle_id': vehicle.id,
            'plate_number': vehicle.plate_number
        }
    
    @staticmethod
    def get_user_vehicles(user_id: str) -> List[Dict]:
        vehicles = Vehicle.query.filter_by(user_id=user_id).all()
        
        return [
            {
                'id': v.id,
                'plate_number': v.plate_number,
                'vehicle_type': v.vehicle_type,
                'brand': v.brand,
                'model': v.model,
                'color': v.color,
                'is_default': v.is_default
            }
            for v in vehicles
        ]
    
    @staticmethod
    def get_parking_history(user_id: str, limit: int = 20) -> List[Dict]:
        orders = ParkingOrder.query.filter_by(
            user_id=user_id
        ).order_by(ParkingOrder.entry_time.desc()).limit(limit).all()
        
        return [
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
