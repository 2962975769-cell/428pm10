from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional
import logging
import json
import uuid

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    PaymentTransaction, ParkingOrder, User, Invoice
)
from app.utils.helpers import (
    generate_id, safe_json_loads, safe_json_dumps
)
from app.utils.encryption import encrypt_data, decrypt_data

logger = logging.getLogger(__name__)

class PaymentService:
    PAYMENT_METHODS = {
        'wechat': '微信支付',
        'alipay': '支付宝',
        'unionpay': '银联支付',
        'etc': 'ETC支付',
        'cash': '现金支付',
        'balance': '余额支付',
        'auto': '无感支付'
    }
    
    PAYMENT_STATUSES = {
        'pending': '待支付',
        'success': '支付成功',
        'failed': '支付失败',
        'refunded': '已退款',
        'cancelled': '已取消',
        'timeout': '已超时'
    }
    
    @staticmethod
    def create_transaction(
        order_id: str,
        user_id: str,
        amount: Decimal,
        payment_method: str,
        discount_amount: Decimal = None,
        expire_minutes: int = 15
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'transaction': None
        }
        
        try:
            if payment_method not in PaymentService.PAYMENT_METHODS:
                result['error'] = f'不支持的支付方式: {payment_method}'
                logger.warning(f"Invalid payment method: {payment_method}")
                return result
            
            if amount <= Decimal('0'):
                result['error'] = '支付金额必须大于0'
                logger.warning(f"Invalid payment amount: {amount}")
                return result
            
            order = ParkingOrder.query.filter_by(id=order_id).first()
            if not order:
                result['error'] = '订单不存在'
                logger.warning(f"Order not found: {order_id}")
                return result
            
            existing_transaction = PaymentTransaction.query.filter(
                PaymentTransaction.order_id == order_id,
                PaymentTransaction.status.in_(['pending', 'success'])
            ).first()
            
            if existing_transaction:
                if existing_transaction.status == 'success':
                    result['error'] = '订单已支付'
                    return result
                
                if existing_transaction.status == 'pending':
                    if existing_transaction.expired_at and datetime.utcnow() < existing_transaction.expired_at:
                        result['success'] = True
                        result['transaction'] = existing_transaction.to_dict()
                        return result
            
            discount_amount = discount_amount or Decimal('0')
            final_amount = amount - discount_amount
            final_amount = max(Decimal('0'), final_amount)
            final_amount = final_amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            transaction = PaymentTransaction(
                id=generate_id('PT'),
                order_id=order_id,
                user_id=user_id,
                payment_method=payment_method,
                amount=amount,
                discount_amount=discount_amount,
                final_amount=final_amount,
                status='pending',
                expired_at=datetime.utcnow() + timedelta(minutes=expire_minutes),
                created_at=datetime.utcnow()
            )
            
            db.session.add(transaction)
            
            try:
                db.session.commit()
                result['success'] = True
                result['transaction'] = transaction.to_dict()
                logger.info(f"Created transaction: {transaction.id} for order: {order_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit transaction: {str(e)}")
                db.session.rollback()
                result['error'] = '创建支付订单失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in create_transaction: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in create_transaction: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def process_payment(
        transaction_id: str,
        payment_info: Dict = None,
        third_party_no: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'transaction': None
        }
        
        try:
            transaction = PaymentTransaction.query.filter_by(id=transaction_id).first()
            if not transaction:
                result['error'] = '支付订单不存在'
                logger.warning(f"Transaction not found: {transaction_id}")
                return result
            
            if transaction.status == 'success':
                result['success'] = True
                result['transaction'] = transaction.to_dict()
                return result
            
            if transaction.status not in ['pending', 'failed']:
                result['error'] = f'支付订单状态无效: {transaction.status}'
                return result
            
            if transaction.expired_at and datetime.utcnow() > transaction.expired_at:
                transaction.status = 'timeout'
                try:
                    db.session.commit()
                except SQLAlchemyError:
                    db.session.rollback()
                result['error'] = '支付订单已超时'
                return result
            
            payment_success = PaymentService._execute_payment(
                transaction, payment_info, third_party_no
            )
            
            if payment_success:
                transaction.status = 'success'
                transaction.paid_at = datetime.utcnow()
                transaction.third_party_no = third_party_no
                transaction.transaction_no = generate_id('TXN')
                
                if payment_info:
                    try:
                        transaction.payment_info = encrypt_data(json.dumps(payment_info))
                    except Exception as e:
                        logger.warning(f"Failed to encrypt payment info: {str(e)}")
                
                order = ParkingOrder.query.filter_by(id=transaction.order_id).first()
                if order:
                    order.status = 'completed'
                    order.paid_at = datetime.utcnow()
                    order.total_amount = transaction.final_amount
                
                try:
                    db.session.commit()
                    result['success'] = True
                    result['transaction'] = transaction.to_dict()
                    logger.info(f"Payment successful: {transaction_id}")
                    
                    cache_key = f'order:{transaction.order_id}:payment'
                    try:
                        redis_client.setex(cache_key, 86400, json.dumps({
                            'status': 'success',
                            'transaction_id': transaction_id,
                            'amount': float(transaction.final_amount)
                        }))
                    except RedisError as e:
                        logger.warning(f"Redis cache error: {str(e)}")
                    
                except SQLAlchemyError as e:
                    logger.error(f"Failed to commit payment: {str(e)}")
                    db.session.rollback()
                    result['error'] = '支付处理失败'
            else:
                transaction.status = 'failed'
                try:
                    db.session.commit()
                except SQLAlchemyError:
                    db.session.rollback()
                result['error'] = '支付失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in process_payment: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in process_payment: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _execute_payment(
        transaction: PaymentTransaction,
        payment_info: Dict = None,
        third_party_no: str = None
    ) -> bool:
        payment_method = transaction.payment_method
        
        if payment_method == 'cash':
            return True
        
        if payment_method == 'balance':
            return PaymentService._process_balance_payment(transaction)
        
        if payment_method == 'etc':
            return PaymentService._process_etc_payment(transaction)
        
        if payment_method in ['wechat', 'alipay', 'unionpay']:
            return PaymentService._process_third_party_payment(
                transaction, payment_info, third_party_no
            )
        
        if payment_method == 'auto':
            return PaymentService._process_auto_payment(transaction)
        
        logger.warning(f"Unknown payment method: {payment_method}")
        return False
    
    @staticmethod
    def _process_balance_payment(transaction: PaymentTransaction) -> bool:
        try:
            user = User.query.filter_by(id=transaction.user_id).first()
            if not user:
                logger.warning(f"User not found for balance payment: {transaction.user_id}")
                return False
            
            if user.balance is None:
                user.balance = Decimal('0')
            
            if user.balance < transaction.final_amount:
                logger.warning(f"Insufficient balance: user={transaction.user_id}, balance={user.balance}, required={transaction.final_amount}")
                return False
            
            user.balance -= transaction.final_amount
            return True
            
        except SQLAlchemyError as e:
            logger.error(f"Balance payment error: {str(e)}")
            return False
    
    @staticmethod
    def _process_etc_payment(transaction: PaymentTransaction) -> bool:
        logger.info(f"Processing ETC payment for transaction: {transaction.id}")
        return True
    
    @staticmethod
    def _process_third_party_payment(
        transaction: PaymentTransaction,
        payment_info: Dict,
        third_party_no: str
    ) -> bool:
        if third_party_no:
            logger.info(f"Third party payment verified: {third_party_no}")
            return True
        
        if payment_info and payment_info.get('success'):
            return True
        
        return False
    
    @staticmethod
    def _process_auto_payment(transaction: PaymentTransaction) -> bool:
        logger.info(f"Processing auto payment for transaction: {transaction.id}")
        return True
    
    @staticmethod
    def process_refund(
        transaction_id: str,
        refund_amount: Decimal = None,
        reason: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            transaction = PaymentTransaction.query.filter_by(id=transaction_id).first()
            if not transaction:
                result['error'] = '支付订单不存在'
                return result
            
            if transaction.status != 'success':
                result['error'] = '只能对未支付的订单不能退款'
                return result
            
            if transaction.refund_status == 'full':
                result['error'] = '订单已全额退款'
                return result
            
            max_refund = transaction.final_amount - (transaction.refund_amount or Decimal('0'))
            
            if refund_amount is None:
                refund_amount = max_refund
            else:
                if refund_amount > max_refund:
                    result['error'] = f'退款金额不能超过可退金额: {max_refund}'
                    return result
            
            refund_success = PaymentService._execute_refund(transaction, refund_amount)
            
            if refund_success:
                transaction.refund_amount = (transaction.refund_amount or Decimal('0')) + refund_amount
                
                if transaction.refund_amount >= transaction.final_amount:
                    transaction.refund_status = 'full'
                else:
                    transaction.refund_status = 'partial'
                
                transaction.refunded_at = datetime.utcnow()
                
                try:
                    db.session.commit()
                    result['success'] = True
                    logger.info(f"Refund successful: {transaction_id}, amount: {refund_amount}")
                except SQLAlchemyError as e:
                    logger.error(f"Failed to commit refund: {str(e)}")
                    db.session.rollback()
                    result['error'] = '退款处理失败'
            else:
                result['error'] = '退款失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in process_refund: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in process_refund: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _execute_refund(transaction: PaymentTransaction, amount: Decimal) -> bool:
        logger.info(f"Executing refund for transaction: {transaction.id}, amount: {amount}")
        
        if transaction.payment_method == 'balance':
            user = User.query.filter_by(id=transaction.user_id).first()
            if user:
                user.balance = (user.balance or Decimal('0')) + amount
        
        return True
    
    @staticmethod
    def get_transaction_status(transaction_id: str) -> Dict:
        result = {
            'success': False,
            'error': None,
            'transaction': None
        }
        
        try:
            transaction = PaymentTransaction.query.filter_by(id=transaction_id).first()
            if not transaction:
                result['error'] = '支付订单不存在'
                return result
            
            result['success'] = True
            result['transaction'] = transaction.to_dict()
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_transaction_status: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def cancel_transaction(transaction_id: str) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            transaction = PaymentTransaction.query.filter_by(id=transaction_id).first()
            if not transaction:
                result['error'] = '支付订单不存在'
                return result
            
            if transaction.status != 'pending':
                result['error'] = '只能取消待支付的订单'
                return result
            
            transaction.status = 'cancelled'
            transaction.updated_at = datetime.utcnow()
            
            try:
                db.session.commit()
                result['success'] = True
                logger.info(f"Transaction cancelled: {transaction_id}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to cancel transaction: {str(e)}")
                db.session.rollback()
                result['error'] = '取消订单失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in cancel_transaction: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
