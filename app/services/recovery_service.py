from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
import logging
import json

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    ParkingOrder, PaymentTransaction, RecoveryRecord, Blacklist, AuditLog, User
)
from app.utils.helpers import generate_id, safe_json_loads, add_days_safe
from app.utils.plate_recognition import normalize_plate

logger = logging.getLogger(__name__)

class RecoveryService:
    RECOVERY_LEVELS = {
        'level_1': '短信通知',
        'level_2': '人工催收',
        'level_3': '法律追偿'
    }
    
    RECOVERY_STATUS = {
        'pending': '待处理',
        'processing': '处理中',
        'resolved': '已解决',
        'failed': '处理失败'
    }
    
    @staticmethod
    def detect_evasion_orders(
        lot_id: str = None,
        days_overdue: int = 3,
        limit: int = 100
    ) -> List[Dict]:
        evasion_orders = []
        
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=days_overdue)
            
            query = ParkingOrder.query.filter(
                ParkingOrder.status == 'abnormal',
                ParkingOrder.exit_time <= cutoff_date,
                ParkingOrder.total_amount > Decimal('0')
            )
            
            if lot_id:
                query = query.filter_by(lot_id=lot_id)
            
            orders = query.order_by(ParkingOrder.exit_time.desc()).limit(limit).all()
            
            for order in orders:
                existing_recovery = RecoveryRecord.query.filter_by(
                    order_id=order.id
                ).first()
                
                if not existing_recovery:
                    overdue_days = (datetime.utcnow() - order.exit_time).days if order.exit_time else 0
                    
                    evasion_orders.append({
                        'order_id': order.id,
                        'plate_number': order.plate_number,
                        'lot_id': order.lot_id,
                        'exit_time': order.exit_time.isoformat() if order.exit_time else None,
                        'overdue_days': overdue_days,
                        'amount': float(order.total_amount) if order.total_amount else 0,
                        'user_id': order.user_id
                    })
            
            return evasion_orders
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in detect_evasion_orders: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in detect_evasion_orders: {str(e)}")
            return []
    
    @staticmethod
    def create_recovery_record(
        order_id: str,
        level: str = 'level_1',
        reason: str = None,
        operator_id: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'recovery_id': None
        }
        
        try:
            if level not in RecoveryService.RECOVERY_LEVELS:
                result['error'] = f'无效的追缴级别: {level}'
                return result
            
            order = ParkingOrder.query.filter_by(id=order_id).first()
            if not order:
                result['error'] = '订单不存在'
                return result
            
            existing = RecoveryRecord.query.filter_by(order_id=order_id).first()
            if existing:
                result['error'] = '该订单已有追缴记录'
                return result
            
            user_info = None
            if order.user_id:
                user = User.query.filter_by(id=order.user_id).first()
                if user:
                    user_info = {
                        'user_id': user.id,
                        'phone': user.phone,
                        'username': user.username
                    }
            
            recovery = RecoveryRecord(
                id=generate_id('RR'),
                order_id=order_id,
                plate_number=order.plate_number,
                lot_id=order.lot_id,
                user_id=order.user_id,
                level=level,
                amount=order.total_amount or Decimal('0'),
                reason=reason or '超时未缴费',
                status='pending',
                operator_id=operator_id,
                created_at=datetime.utcnow()
            )
            
            db.session.add(recovery)
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=operator_id or 'system',
                action='create_recovery',
                resource_type='recovery_record',
                resource_id=recovery.id,
                details={
                    'order_id': order_id,
                    'plate_number': order.plate_number,
                    'level': level,
                    'amount': float(order.total_amount) if order.total_amount else 0
                },
                risk_level='medium',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                result['recovery_id'] = recovery.id
                result['user_info'] = user_info
                
                logger.info(f"Recovery record created: {recovery.id} for order {order_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit recovery record: {str(e)}")
                db.session.rollback()
                result['error'] = '创建追缴记录失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in create_recovery_record: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in create_recovery_record: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def process_level_1_notification(recovery_id: str, operator_id: str = None) -> Dict:
        result = {
            'success': False,
            'error': None,
            'notification_sent': False
        }
        
        try:
            recovery = RecoveryRecord.query.filter_by(id=recovery_id).first()
            if not recovery:
                result['error'] = '追缴记录不存在'
                return result
            
            if recovery.status != 'pending':
                result['error'] = f'追缴记录状态无效: {recovery.status}'
                return result
            
            user = None
            if recovery.user_id:
                user = User.query.filter_by(id=recovery.user_id).first()
            
            if user and user.phone:
                notification_sent = RecoveryService._send_sms_notification(
                    phone=user.phone,
                    plate_number=recovery.plate_number,
                    amount=recovery.amount
                )
                result['notification_sent'] = notification_sent
            else:
                result['notification_sent'] = False
                result['error'] = '未找到用户联系方式'
            
            recovery.status = 'processing'
            recovery.level_1_completed_at = datetime.utcnow()
            recovery.notes = f'已发送短信通知' if result['notification_sent'] else '无法发送通知'
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=operator_id or 'system',
                action='level_1_notification',
                resource_type='recovery_record',
                resource_id=recovery_id,
                details={
                    'notification_sent': result['notification_sent'],
                    'has_user_phone': user is not None and user.phone is not None
                },
                risk_level='low',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                logger.info(f"Level 1 notification processed for recovery: {recovery_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit level 1 notification: {str(e)}")
                db.session.rollback()
                result['error'] = '处理通知失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in process_level_1_notification: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in process_level_1_notification: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _send_sms_notification(phone: str, plate_number: str, amount: Decimal) -> bool:
        logger.info(f"SMS notification would be sent to {phone}: 您的车辆 {plate_number} 欠费 {amount} 元，请尽快缴费。")
        return True
    
    @staticmethod
    def escalate_to_level_2(recovery_id: str, operator_id: str = None, reason: str = None) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            recovery = RecoveryRecord.query.filter_by(id=recovery_id).first()
            if not recovery:
                result['error'] = '追缴记录不存在'
                return result
            
            if recovery.level != 'level_1':
                result['error'] = f'当前级别不是level_1，无法升级'
                return result
            
            if not recovery.level_1_completed_at:
                result['error'] = '未完成level_1处理'
                return result
            
            level_1_date = recovery.level_1_completed_at
            days_since_level_1 = (datetime.utcnow() - level_1_date).days
            
            if days_since_level_1 < 3:
                result['error'] = f'距离level_1处理未满3天，当前已过{days_since_level_1}天'
                return result
            
            recovery.level = 'level_2'
            recovery.level_2_started_at = datetime.utcnow()
            recovery.status = 'processing'
            
            if reason:
                recovery.notes = (recovery.notes or '') + f'\n升级原因: ' + reason
            
            plate_normalized = normalize_plate(recovery.plate_number)
            blacklist = Blacklist(
                id=generate_id('BL'),
                plate_number=plate_normalized,
                reason=f'欠费未缴费追缴升级: {reason or "超时未缴费"}',
                level='high',
                source='recovery_escalation',
                effective_date=datetime.utcnow().date(),
                is_active=True
            )
            db.session.add(blacklist)
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=operator_id or 'system',
                action='escalate_to_level_2',
                resource_type='recovery_record',
                resource_id=recovery_id,
                details={
                    'previous_level': 'level_1',
                    'new_level': 'level_2',
                    'added_to_blacklist': True
                },
                risk_level='high',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                logger.info(f"Recovery escalated to level 2: {recovery_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit escalation: {str(e)}")
                db.session.rollback()
                result['error'] = '升级追缴级别失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in escalate_to_level_2: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in escalate_to_level_2: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def escalate_to_level_3(recovery_id: str, operator_id: str = None, reason: str = None) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            recovery = RecoveryRecord.query.filter_by(id=recovery_id).first()
            if not recovery:
                result['error'] = '追缴记录不存在'
                return result
            
            if recovery.level != 'level_2':
                result['error'] = f'当前级别不是level_2，无法升级'
                return result
            
            if not recovery.level_2_started_at:
                result['error'] = '未开始level_2处理'
                return result
            
            level_2_date = recovery.level_2_started_at
            days_since_level_2 = (datetime.utcnow() - level_2_date).days
            
            if days_since_level_2 < 7:
                result['error'] = f'距离level_2处理未满7天，当前已过{days_since_level_2}天'
                return result
            
            recovery.level = 'level_3'
            recovery.level_3_started_at = datetime.utcnow()
            recovery.status = 'processing'
            
            if reason:
                recovery.notes = (recovery.notes or '') + f'\n升级原因: ' + reason
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=operator_id or 'system',
                action='escalate_to_level_3',
                resource_type='recovery_record',
                resource_id=recovery_id,
                details={
                    'previous_level': 'level_2',
                    'new_level': 'level_3',
                    'reason': reason or '法律追偿'
                },
                risk_level='high',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                logger.info(f"Recovery escalated to level 3: {recovery_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit escalation: {str(e)}")
                db.session.rollback()
                result['error'] = '升级追缴级别失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in escalate_to_level_3: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in escalate_to_level_3: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def resolve_recovery(
        recovery_id: str,
        payment_amount: Decimal,
        payment_method: str,
        operator_id: str = None,
        notes: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            recovery = RecoveryRecord.query.filter_by(id=recovery_id).first()
            if not recovery:
                result['error'] = '追缴记录不存在'
                return result
            
            if recovery.status == 'resolved':
                result['error'] = '该追缴记录已解决'
                return result
            
            order = ParkingOrder.query.filter_by(id=recovery.order_id).first()
            if not order:
                result['error'] = '订单不存在'
                return result
            
            if payment_amount < recovery.amount:
                result['error'] = f'支付金额{payment_amount}小于应缴金额{recovery.amount}'
                return result
            
            transaction = PaymentTransaction(
                id=generate_id('PT'),
                order_id=order.id,
                user_id=order.user_id,
                payment_method=payment_method,
                amount=recovery.amount,
                final_amount=payment_amount,
                status='success',
                paid_at=datetime.utcnow(),
                created_at=datetime.utcnow()
            )
            db.session.add(transaction)
            
            order.status = 'completed'
            order.paid_at = datetime.utcnow()
            
            recovery.status = 'resolved'
            recovery.resolved_at = datetime.utcnow()
            recovery.resolved_by = operator_id
            recovery.payment_amount = payment_amount
            recovery.payment_method = payment_method
            recovery.notes = notes
            
            plate_normalized = normalize_plate(recovery.plate_number)
            blacklist = Blacklist.query.filter_by(
                plate_number=plate_normalized,
                is_active=True
            ).first()
            
            if blacklist:
                blacklist.is_active = False
                blacklist.release_reason = '已补缴费用'
                blacklist.released_at = datetime.utcnow()
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=operator_id or 'system',
                action='resolve_recovery',
                resource_type='recovery_record',
                resource_id=recovery_id,
                details={
                    'order_id': recovery.order_id,
                    'payment_amount': float(payment_amount),
                    'payment_method': payment_method,
                    'blacklist_released': blacklist is not None
                },
                risk_level='low',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                logger.info(f"Recovery resolved: {recovery_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit recovery resolution: {str(e)}")
                db.session.rollback()
                result['error'] = '解决追缴失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in resolve_recovery: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in resolve_recovery: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def get_pending_recoveries(
        lot_id: str = None,
        level: str = None,
        limit: int = 100
    ) -> List[Dict]:
        try:
            query = RecoveryRecord.query.filter_by(status='pending')
            
            if lot_id:
                query = query.filter_by(lot_id=lot_id)
            
            if level:
                query = query.filter_by(level=level)
            
            recoveries = query.order_by(RecoveryRecord.created_at.desc()).limit(limit).all()
            
            return [
                {
                    'id': r.id,
                    'order_id': r.order_id,
                    'plate_number': r.plate_number,
                    'lot_id': r.lot_id,
                    'user_id': r.user_id,
                    'level': r.level,
                    'level_name': RecoveryService.RECOVERY_LEVELS.get(r.level),
                    'amount': float(r.amount),
                    'reason': r.reason,
                    'status': r.status,
                    'created_at': r.created_at.isoformat() if r.created_at else None
                }
                for r in recoveries
            ]
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_pending_recoveries: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in get_pending_recoveries: {str(e)}")
            return []
