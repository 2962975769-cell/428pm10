from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple
import logging
import json

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    ParkingOrder, ParkingZone, ZonePricing, 
    PricingRule, Vehicle, Member
)
from app.utils.helpers import (
    generate_id, calculate_duration, is_peak_hour, 
    is_holiday, add_days_safe, safe_json_loads
)

logger = logging.getLogger(__name__)

class BillingService:
    FREE_DURATION_KEY = 'free_duration'
    BASE_RATE_KEY = 'base_rate'
    BASE_DURATION_KEY = 'base_duration'
    INCREMENTAL_RATE_KEY = 'incremental_rate'
    INCREMENTAL_DURATION_KEY = 'incremental_duration'
    MAX_DAILY_RATE_KEY = 'max_daily_rate'
    
    @staticmethod
    def calculate_parking_fee(
        order_id: str,
        exit_time: datetime = None,
        user_id: str = None,
        force_recalculate: bool = False
    ) -> Dict:
        result = {
            'order_id': order_id,
            'success': False,
            'error': None,
            'base_amount': Decimal('0'),
            'discount_amount': Decimal('0'),
            'final_amount': Decimal('0'),
            'details': {},
            'breakdown': []
        }
        
        try:
            order = ParkingOrder.query.filter_by(id=order_id).first()
            if not order:
                result['error'] = '订单不存在'
                logger.warning(f"Calculate fee failed: order {order_id} not found")
                return result
            
            if order.total_amount is not None and not force_recalculate:
                result['success'] = True
                result['base_amount'] = order.total_amount or Decimal('0')
                result['final_amount'] = order.total_amount or Decimal('0')
                result['pre_calculated'] = True
                return result
            
            if exit_time is None:
                exit_time = datetime.utcnow()
            
            entry_time = order.entry_time or datetime.utcnow()
            
            if entry_time > exit_time:
                logger.warning(f"Entry time {entry_time} > exit time {exit_time} for order {order_id}")
                exit_time = entry_time + timedelta(minutes=1)
            
            zone = None
            pricing = None
            
            if order.zone_id:
                zone = ParkingZone.query.filter_by(id=order.zone_id).first()
                if zone:
                    pricing = ZonePricing.query.filter_by(
                        zone_id=zone.id,
                        is_active=True
                    ).first()
            
            if not pricing:
                pricing = BillingService._get_default_pricing()
            
            total_minutes = calculate_duration(entry_time, exit_time)
            result['details']['total_minutes'] = total_minutes
            result['details']['entry_time'] = entry_time.isoformat()
            result['details']['exit_time'] = exit_time.isoformat()
            
            breakdown = []
            total_amount = Decimal('0')
            
            if total_minutes <= pricing.free_duration:
                result['details']['free_applied'] = True
                result['details']['free_duration_minutes'] = pricing.free_duration
                result['breakdown'] = [{
                    'type': 'free',
                    'minutes': total_minutes,
                    'amount': 0
                }]
                result['base_amount'] = Decimal('0')
                result['final_amount'] = Decimal('0')
                result['success'] = True
                return result
            
            billable_minutes = total_minutes - pricing.free_duration
            result['details']['billable_minutes'] = billable_minutes
            
            daily_amounts = BillingService._calculate_by_days(
                entry_time, exit_time, pricing, order.vehicle_type or 'car'
            )
            
            for day_amount in daily_amounts:
                breakdown.append(day_amount)
                total_amount += day_amount['amount']
            
            if pricing.max_daily_rate:
                days_count = len(set(d['date'] for d in daily_amounts))
                if days_count > 0:
                    max_total = pricing.max_daily_rate * days_count
                    if total_amount > max_total:
                        breakdown.append({
                            'type': 'daily_cap',
                            'minutes': 0,
                            'amount': float(total_amount - max_total),
                            'description': '每日封顶优惠'
                        })
                        total_amount = max_total
            
            result['base_amount'] = total_amount
            result['breakdown'] = breakdown
            
            discount_info = BillingService._calculate_discounts(
                user_id, order, total_amount, pricing
            )
            
            result['discount_amount'] = discount_info['total_discount']
            result['final_amount'] = discount_info['final_amount']
            result['details']['discounts'] = discount_info['details']
            
            result['success'] = True
            
            order.total_amount = result['final_amount']
            try:
                db.session.commit()
            except SQLAlchemyError as e:
                logger.error(f"Failed to update order amount: {str(e)}")
                db.session.rollback()
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in calculate_parking_fee: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            db.session.rollback()
            return result
        except Exception as e:
            logger.error(f"Unexpected error in calculate_parking_fee: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _calculate_by_days(
        entry_time: datetime,
        exit_time: datetime,
        pricing: ZonePricing,
        vehicle_type: str
    ) -> List[Dict]:
        breakdown = []
        
        try:
            current = entry_time
            day_start = datetime.combine(current.date(), datetime.min.time())
            next_day = day_start + timedelta(days=1)
            
            while current < exit_time:
                period_end = min(next_day, exit_time)
                period_minutes = calculate_duration(current, period_end)
                
                if period_minutes > 0:
                    period_amount = BillingService._calculate_period_fee(
                        period_minutes, pricing, current
                    )
                    
                    is_peak = is_peak_hour(current)
                    
                    breakdown.append({
                        'type': 'parking',
                        'date': current.date().isoformat(),
                        'start_time': current.isoformat(),
                        'end_time': period_end.isoformat(),
                        'minutes': period_minutes,
                        'is_peak': is_peak,
                        'amount': float(period_amount)
                    })
                
                current = next_day
                try:
                    next_day = current + timedelta(days=1)
                except OverflowError:
                    logger.warning("Date overflow detected, stopping calculation")
                    break
            
            return breakdown
            
        except Exception as e:
            logger.error(f"Error in _calculate_by_days: {str(e)}")
            return []
    
    @staticmethod
    def _calculate_period_fee(
        minutes: int,
        pricing: ZonePricing,
        check_time: datetime
    ) -> Decimal:
        if minutes <= 0:
            return Decimal('0')
        
        multiplier = Decimal('1.0')
        
        if is_peak_hour(check_time):
            multiplier = pricing.peak_multiplier or Decimal('1.0')
        else:
            multiplier = pricing.off_peak_multiplier or Decimal('1.0')
        
        if minutes <= pricing.base_duration:
            return (pricing.base_rate * multiplier).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        
        remaining = minutes - pricing.base_duration
        increments = (remaining + pricing.incremental_duration - 1) // pricing.incremental_duration
        
        total = pricing.base_rate + (Decimal(str(increments)) * pricing.incremental_rate)
        total = total * multiplier
        
        return total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    
    @staticmethod
    def _calculate_discounts(
        user_id: str,
        order: ParkingOrder,
        base_amount: Decimal,
        pricing: ZonePricing
    ) -> Dict:
        result = {
            'total_discount': Decimal('0'),
            'final_amount': base_amount,
            'details': []
        }
        
        if base_amount <= Decimal('0'):
            return result
        
        try:
            if user_id:
                member = Member.query.filter_by(
                    user_id=user_id,
                    status='active'
                ).first()
                
                if member:
                    from app.services.user_service import UserService
                    discount_info = UserService.get_member_discount(user_id, base_amount)
                    
                    if discount_info.get('is_member'):
                        member_discount = Decimal(str(discount_info.get('discount_amount', 0)))
                        member_discount = member_discount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                        
                        result['total_discount'] += member_discount
                        result['details'].append({
                            'type': 'member',
                            'level': member.member_level,
                            'discount_rate': discount_info.get('discount_rate', 0),
                            'amount': float(member_discount)
                        })
            
            if order.coupon_code:
                coupon_discount = BillingService._apply_coupon(order.coupon_code, base_amount)
                if coupon_discount > Decimal('0'):
                    result['total_discount'] += coupon_discount
                    result['details'].append({
                        'type': 'coupon',
                        'code': order.coupon_code,
                        'amount': float(coupon_discount)
                    })
            
            result['final_amount'] = max(Decimal('0'), base_amount - result['total_discount'])
            result['final_amount'] = result['final_amount'].quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _calculate_discounts: {str(e)}")
            return result
        except Exception as e:
            logger.error(f"Error in _calculate_discounts: {str(e)}")
            return result
    
    @staticmethod
    def _apply_coupon(coupon_code: str, base_amount: Decimal) -> Decimal:
        if not coupon_code:
            return Decimal('0')
        
        try:
            cache_key = f'coupon:{coupon_code}'
            try:
                cached = redis_client.get(cache_key)
                if cached:
                    coupon_data = safe_json_loads(cached)
                    return BillingService._calculate_coupon_discount(coupon_data, base_amount)
            except RedisError as e:
                logger.warning(f"Redis error fetching coupon: {str(e)}")
            
            return Decimal('0')
            
        except Exception as e:
            logger.error(f"Error in _apply_coupon: {str(e)}")
            return Decimal('0')
    
    @staticmethod
    def _calculate_coupon_discount(coupon_data: Dict, base_amount: Decimal) -> Decimal:
        if not coupon_data:
            return Decimal('0')
        
        try:
            coupon_type = coupon_data.get('type', 'fixed')
            value = Decimal(str(coupon_data.get('value', 0)))
            min_amount = Decimal(str(coupon_data.get('min_amount', 0)))
            
            if base_amount < min_amount:
                return Decimal('0')
            
            if coupon_type == 'fixed':
                return value
            elif coupon_type == 'percentage':
                discount = base_amount * (value / Decimal('100'))
                max_discount = Decimal(str(coupon_data.get('max_discount', 0)))
                if max_discount > 0 and discount > max_discount:
                    return max_discount
                return discount
            
            return Decimal('0')
        except Exception as e:
            logger.error(f"Error calculating coupon discount: {str(e)}")
            return Decimal('0')
    
    @staticmethod
    def _get_default_pricing() -> ZonePricing:
        default_pricing = ZonePricing(
            id='DEFAULT_PRICING',
            base_rate=Decimal('5.00'),
            base_duration=60,
            incremental_rate=Decimal('2.00'),
            incremental_duration=30,
            free_duration=15,
            peak_multiplier=Decimal('1.5'),
            off_peak_multiplier=Decimal('1.0')
        )
        return default_pricing
    
    @staticmethod
    def get_pricing_cache(zone_id: str) -> Optional[Dict]:
        try:
            cache_key = f'pricing:zone:{zone_id}'
            cached = redis_client.get(cache_key)
            if cached:
                return safe_json_loads(cached)
            return None
        except RedisError as e:
            logger.warning(f"Redis error getting pricing cache: {str(e)}")
            return None
    
    @staticmethod
    def set_pricing_cache(zone_id: str, pricing_data: Dict, ttl: int = 3600):
        try:
            cache_key = f'pricing:zone:{zone_id}'
            redis_client.setex(cache_key, ttl, json.dumps(pricing_data, default=str))
        except RedisError as e:
            logger.warning(f"Redis error setting pricing cache: {str(e)}")
    
    @staticmethod
    def invalidate_pricing_cache(zone_id: str):
        try:
            cache_key = f'pricing:zone:{zone_id}'
            redis_client.delete(cache_key)
        except RedisError as e:
            logger.warning(f"Redis error invalidating pricing cache: {str(e)}")
