from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
import logging
import json

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    ParkingOrder, ParkingLot, ParkingZone, ParkingSpace, Vehicle,
    PaymentTransaction
)
from app.utils.helpers import generate_id, safe_json_loads
from app.utils.plate_recognition import normalize_plate
from app.services.anti_evasion_service import AntiEvasionService
from app.services.billing_service import BillingService
from app.services.payment_service import PaymentService

logger = logging.getLogger(__name__)

class ParkingService:
    GATE_EVENT_ENTRY = 'entry'
    GATE_EVENT_EXIT = 'exit'
    
    ORDER_STATUS_ACTIVE = 'active'
    ORDER_STATUS_COMPLETED = 'completed'
    ORDER_STATUS_CANCELLED = 'cancelled'
    ORDER_STATUS_ABNORMAL = 'abnormal'
    
    @staticmethod
    def process_entry(
        plate_number: str,
        lot_id: str,
        entry_time: datetime = None,
        user_id: str = None,
        vehicle_type: str = 'car',
        confidence: float = 1.0,
        device_id: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'order_id': None,
            'order': None,
            'warnings': []
        }
        
        try:
            if not plate_number:
                result['error'] = '车牌号不能为空'
                return result
            
            if not lot_id:
                result['error'] = '停车场ID不能为空'
                return result
            
            plate_normalized = normalize_plate(plate_number)
            
            verification = AntiEvasionService.verify_plate_recognition(
                raw_plate=plate_number,
                confidence=confidence,
                lot_id=lot_id
            )
            
            if not verification['is_valid']:
                result['warnings'].extend(verification.get('issues', []))
            
            if verification['suggestions']:
                result['warnings'].append({
                    'type': 'plate_correction',
                    'message': '车牌号已自动校正',
                    'original': plate_number,
                    'corrected': verification['corrected_plate']
                })
                plate_normalized = verification['corrected_plate']
            
            blacklist_check = AntiEvasionService.check_blacklist(
                plate_number=plate_normalized,
                lot_id=lot_id
            )
            
            if blacklist_check.get('is_blacklisted'):
                result['error'] = '该车辆在黑名单中，禁止入场'
                result['blacklist_info'] = {
                    'level': blacklist_check.get('level'),
                    'reason': blacklist_check.get('reason')
                }
                logger.warning(f"Blacklisted vehicle denied entry: {plate_normalized}")
                return result
            
            existing_active = ParkingOrder.query.filter_by(
                plate_number=plate_normalized,
                lot_id=lot_id,
                status=ParkingService.ORDER_STATUS_ACTIVE
            ).first()
            
            if existing_active:
                result['success'] = True
                result['order_id'] = existing_active.id
                result['order'] = existing_active.to_dict()
                result['warnings'].append({
                    'type': 'duplicate_entry',
                    'message': '该车辆已有在场记录'
                })
                logger.info(f"Duplicate entry detected for: {plate_normalized}")
                return result
            
            lot = ParkingLot.query.filter_by(id=lot_id).first()
            if not lot:
                result['error'] = '停车场不存在'
                return result
            
            available_space = ParkingService._find_available_space(lot_id, vehicle_type)
            
            if entry_time is None:
                entry_time = datetime.utcnow()
            
            vehicle = Vehicle.query.filter_by(plate_number=plate_normalized).first()
            if not vehicle and user_id:
                vehicle = Vehicle(
                    id=generate_id('V'),
                    user_id=user_id,
                    plate_number=plate_normalized,
                    vehicle_type=vehicle_type,
                    created_at=datetime.utcnow()
                )
                db.session.add(vehicle)
            
            order = ParkingOrder(
                id=generate_id('PO'),
                lot_id=lot_id,
                zone_id=available_space.zone_id if available_space else None,
                space_id=available_space.id if available_space else None,
                vehicle_id=vehicle.id if vehicle else None,
                user_id=user_id,
                plate_number=plate_normalized,
                vehicle_type=vehicle_type,
                entry_time=entry_time,
                entry_device_id=device_id,
                status=ParkingService.ORDER_STATUS_ACTIVE,
                created_at=datetime.utcnow()
            )
            
            db.session.add(order)
            
            if available_space:
                available_space.is_occupied = True
                available_space.occupied_since = entry_time
            
            try:
                db.session.commit()
                result['success'] = True
                result['order_id'] = order.id
                result['order'] = order.to_dict()
                
                if available_space:
                    result['space_info'] = {
                        'id': available_space.id,
                        'space_number': available_space.space_number,
                        'zone_id': available_space.zone_id
                    }
                
                cache_key = f'order:active:{plate_normalized}:{lot_id}'
                try:
                    redis_client.setex(
                        cache_key,
                        86400,
                        json.dumps({
                            'order_id': order.id,
                            'plate_number': plate_normalized,
                            'entry_time': entry_time.isoformat()
                        }, default=str)
                    )
                except RedisError as e:
                    logger.warning(f"Redis cache error: {str(e)}")
                
                logger.info(f"Vehicle entry processed: {plate_normalized}, order: {order.id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit entry: {str(e)}")
                db.session.rollback()
                result['error'] = '入场登记失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in process_entry: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in process_entry: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _find_available_space(lot_id: str, vehicle_type: str = 'car') -> Optional[ParkingSpace]:
        try:
            query = ParkingSpace.query.filter_by(
                lot_id=lot_id,
                is_occupied=False
            )
            
            if vehicle_type:
                query = query.filter(
                    (ParkingSpace.vehicle_type == vehicle_type) | (ParkingSpace.vehicle_type.is_(None))
                )
            
            available_space = query.order_by(ParkingSpace.priority.desc()).first()
            
            return available_space
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _find_available_space: {str(e)}")
            return None
    
    @staticmethod
    def process_exit(
        plate_number: str,
        lot_id: str,
        exit_time: datetime = None,
        payment_method: str = None,
        confidence: float = 1.0,
        device_id: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'order_id': None,
            'order': None,
            'payment_info': None,
            'gate_should_open': False
        }
        
        try:
            if not plate_number:
                result['error'] = '车牌号不能为空'
                return result
            
            if not lot_id:
                result['error'] = '停车场ID不能为空'
                return result
            
            plate_normalized = normalize_plate(plate_number)
            
            order = ParkingOrder.query.filter_by(
                plate_number=plate_normalized,
                lot_id=lot_id,
                status=ParkingService.ORDER_STATUS_ACTIVE
            ).order_by(ParkingOrder.entry_time.desc()).first()
            
            if not order:
                result['error'] = '未找到有效的入场记录'
                result['gate_should_open'] = False
                
                AntiEvasionService.detect_abnormal_behavior(
                    order_id=None,
                    behavior_type='abnormal_exit',
                    details={
                        'plate_number': plate_normalized,
                        'lot_id': lot_id,
                        'message': '出场时未找到入场记录'
                    },
                    risk_level='medium'
                )
                
                logger.warning(f"Exit without entry: {plate_normalized}")
                return result
            
            if exit_time is None:
                exit_time = datetime.utcnow()
            
            if order.entry_time:
                consistency = AntiEvasionService.verify_entry_exit_consistency(
                    entry_plate=order.plate_number,
                    exit_plate=plate_normalized,
                    entry_time=order.entry_time,
                    exit_time=exit_time,
                    lot_id=lot_id
                )
                
                if not consistency['is_consistent']:
                    result['error'] = '出场验证不通过，请联系管理员'
                    result['consistency_issues'] = consistency['issues']
                    result['gate_should_open'] = False
                    logger.warning(f"Consistency check failed for order {order.id}: {consistency['issues']}")
                    return result
            
            billing_result = BillingService.calculate_parking_fee(
                order_id=order.id,
                exit_time=exit_time
            )
            
            if not billing_result.get('success'):
                result['error'] = billing_result.get('error', '费用计算失败')
                return result
            
            final_amount = billing_result.get('final_amount', Decimal('0'))
            
            if final_amount <= Decimal('0'):
                return ParkingService._process_free_exit(order, exit_time, device_id, result)
            
            if order.pre_paid:
                return ParkingService._process_prepaid_exit(order, exit_time, device_id, result)
            
            if payment_method:
                payment_result = ParkingService._process_payment_at_exit(
                    order=order,
                    final_amount=final_amount,
                    payment_method=payment_method
                )
                
                if payment_result.get('success'):
                    return ParkingService._complete_exit(order, exit_time, device_id, payment_result, result)
                else:
                    result['error'] = payment_result.get('error', '支付失败')
                    return result
            
            result['error'] = '请先完成支付'
            result['payment_required'] = True
            result['amount'] = float(final_amount)
            result['billing_details'] = billing_result
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in process_exit: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in process_exit: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _process_free_exit(
        order: ParkingOrder,
        exit_time: datetime,
        device_id: str,
        result: Dict
    ) -> Dict:
        try:
            order.status = ParkingService.ORDER_STATUS_COMPLETED
            order.exit_time = exit_time
            order.exit_device_id = device_id
            order.total_amount = Decimal('0')
            order.paid_at = exit_time
            
            if order.space_id:
                space = ParkingSpace.query.filter_by(id=order.space_id).first()
                if space:
                    space.is_occupied = False
                    space.occupied_since = None
            
            db.session.commit()
            
            result['success'] = True
            result['order_id'] = order.id
            result['order'] = order.to_dict()
            result['gate_should_open'] = True
            result['amount'] = 0.0
            
            cache_key = f'order:active:{order.plate_number}:{order.lot_id}'
            try:
                redis_client.delete(cache_key)
            except RedisError:
                pass
            
            logger.info(f"Free exit processed: {order.plate_number}, order: {order.id}")
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _process_free_exit: {str(e)}")
            db.session.rollback()
            result['error'] = '出场处理失败'
            return result
    
    @staticmethod
    def _process_prepaid_exit(
        order: ParkingOrder,
        exit_time: datetime,
        device_id: str,
        result: Dict
    ) -> Dict:
        try:
            order.status = ParkingService.ORDER_STATUS_COMPLETED
            order.exit_time = exit_time
            order.exit_device_id = device_id
            
            if order.space_id:
                space = ParkingSpace.query.filter_by(id=order.space_id).first()
                if space:
                    space.is_occupied = False
                    space.occupied_since = None
            
            db.session.commit()
            
            result['success'] = True
            result['order_id'] = order.id
            result['order'] = order.to_dict()
            result['gate_should_open'] = True
            result['pre_paid'] = True
            
            cache_key = f'order:active:{order.plate_number}:{order.lot_id}'
            try:
                redis_client.delete(cache_key)
            except RedisError:
                pass
            
            logger.info(f"Prepaid exit processed: {order.plate_number}, order: {order.id}")
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _process_prepaid_exit: {str(e)}")
            db.session.rollback()
            result['error'] = '出场处理失败'
            return result
    
    @staticmethod
    def _process_payment_at_exit(
        order: ParkingOrder,
        final_amount: Decimal,
        payment_method: str
    ) -> Dict:
        payment_result = PaymentService.create_transaction(
            order_id=order.id,
            user_id=order.user_id,
            amount=final_amount,
            payment_method=payment_method,
            expire_minutes=5
        )
        
        if not payment_result.get('success'):
            return payment_result
        
        transaction = payment_result.get('transaction')
        if transaction:
            process_result = PaymentService.process_payment(
                transaction_id=transaction.get('id'),
                payment_info={'auto_process': True}
            )
            
            return process_result
        
        return {'success': False, 'error': '支付订单创建失败'}
    
    @staticmethod
    def _complete_exit(
        order: ParkingOrder,
        exit_time: datetime,
        device_id: str,
        payment_result: Dict,
        result: Dict
    ) -> Dict:
        try:
            order.status = ParkingService.ORDER_STATUS_COMPLETED
            order.exit_time = exit_time
            order.exit_device_id = device_id
            order.paid_at = exit_time
            
            if order.space_id:
                space = ParkingSpace.query.filter_by(id=order.space_id).first()
                if space:
                    space.is_occupied = False
                    space.occupied_since = None
            
            db.session.commit()
            
            result['success'] = True
            result['order_id'] = order.id
            result['order'] = order.to_dict()
            result['payment_info'] = payment_result
            result['gate_should_open'] = True
            
            cache_key = f'order:active:{order.plate_number}:{order.lot_id}'
            try:
                redis_client.delete(cache_key)
            except RedisError:
                pass
            
            logger.info(f"Exit completed: {order.plate_number}, order: {order.id}")
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _complete_exit: {str(e)}")
            db.session.rollback()
            result['error'] = '出场处理失败'
            return result
    
    @staticmethod
    def get_active_orders(lot_id: str = None, limit: int = 100) -> List[Dict]:
        try:
            query = ParkingOrder.query.filter_by(
                status=ParkingService.ORDER_STATUS_ACTIVE
            )
            
            if lot_id:
                query = query.filter_by(lot_id=lot_id)
            
            orders = query.order_by(ParkingOrder.entry_time.desc()).limit(limit).all()
            
            return [order.to_dict() for order in orders]
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_active_orders: {str(e)}")
            return []
    
    @staticmethod
    def get_parking_statistics(lot_id: str, date: datetime = None) -> Dict:
        result = {
            'lot_id': lot_id,
            'total_entries': 0,
            'total_exits': 0,
            'current_occupied': 0,
            'total_revenue': Decimal('0'),
            'average_duration': 0
        }
        
        try:
            if date is None:
                date = datetime.utcnow().date()
            
            day_start = datetime.combine(date, datetime.min.time())
            day_end = day_start + timedelta(days=1)
            
            entries = ParkingOrder.query.filter(
                ParkingOrder.lot_id == lot_id,
                ParkingOrder.entry_time >= day_start,
                ParkingOrder.entry_time < day_end
            ).count()
            
            exits = ParkingOrder.query.filter(
                ParkingOrder.lot_id == lot_id,
                ParkingOrder.exit_time >= day_start,
                ParkingOrder.exit_time < day_end,
                ParkingOrder.status == ParkingService.ORDER_STATUS_COMPLETED
            ).count()
            
            occupied = ParkingOrder.query.filter_by(
                lot_id=lot_id,
                status=ParkingService.ORDER_STATUS_ACTIVE
            ).count()
            
            from sqlalchemy import func
            revenue = db.session.query(
                func.sum(ParkingOrder.total_amount)
            ).filter(
                ParkingOrder.lot_id == lot_id,
                ParkingOrder.exit_time >= day_start,
                ParkingOrder.exit_time < day_end,
                ParkingOrder.status == ParkingService.ORDER_STATUS_COMPLETED
            ).scalar()
            
            result.update({
                'total_entries': entries,
                'total_exits': exits,
                'current_occupied': occupied,
                'total_revenue': float(revenue or Decimal('0'))
            })
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_parking_statistics: {str(e)}")
            return result
