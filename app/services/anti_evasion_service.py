from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import logging
import json

from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from app.extensions import db, redis_client
from app.models import (
    Vehicle, ParkingOrder, Blacklist, AbnormalBehavior, 
    ParkingSpace, ParkingLot, AuditLog
)
from app.utils.plate_recognition import (
    validate_plate, correct_plate, calculate_plate_similarity, 
    generate_plate_variants, normalize_plate
)
from app.utils.helpers import generate_id, safe_json_loads, add_days_safe

logger = logging.getLogger(__name__)

class AntiEvasionService:
    PLATE_CONFIDENCE_THRESHOLD = 0.85
    SUSPICIOUS_BEHAVIOR_THRESHOLD = 3
    BLACKLIST_AUTO_DURATION_DAYS = 30
    PLATE_SIMILARITY_MATCH_THRESHOLD = 0.9
    PLATE_SIMILARITY_WARNING_THRESHOLD = 0.7
    
    BEHAVIOR_TYPES = {
        'plate_mismatch': '车牌不匹配',
        'suspicious_duration': '异常短暂停留',
        'frequent_entry': '频繁进出',
        'low_confidence': '低置信度识别',
        'no_payment_attempt': '未尝试支付',
        'gate_force': '道闸强行通过',
        'abnormal_exit': '异常出场'
    }
    
    @staticmethod
    def verify_plate_recognition(
        raw_plate: str,
        confidence: float,
        lot_id: str,
        additional_context: Dict = None
    ) -> Dict:
        result = {
            'is_valid': False,
            'corrected_plate': None,
            'confidence': confidence,
            'issues': [],
            'suggestions': [],
            'similar_vehicles': []
        }
        
        try:
            if not raw_plate:
                result['issues'].append({
                    'type': 'empty_plate',
                    'message': '车牌号为空'
                })
                return result
            
            plate_normalized = normalize_plate(raw_plate)
            
            if confidence < AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD:
                result['issues'].append({
                    'type': 'low_confidence',
                    'message': f'识别置信度{confidence:.2f}低于阈值{AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD}',
                    'confidence': confidence,
                    'threshold': AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD
                })
            
            is_valid, validation_issues = validate_plate(plate_normalized)
            if not is_valid:
                result['issues'].extend(validation_issues)
            
            corrected = correct_plate(plate_normalized)
            result['corrected_plate'] = corrected
            
            if corrected != plate_normalized:
                similarity = calculate_plate_similarity(raw_plate, corrected)
                result['suggestions'].append({
                    'original': raw_plate,
                    'normalized': plate_normalized,
                    'corrected': corrected,
                    'similarity': similarity
                })
            
            similar_vehicles = AntiEvasionService._find_similar_vehicles(
                corrected, lot_id, AntiEvasionService.PLATE_SIMILARITY_WARNING_THRESHOLD
            )
            if similar_vehicles:
                result['similar_vehicles'] = similar_vehicles
                
                for similar in similar_vehicles:
                    if similar['similarity'] >= AntiEvasionService.PLATE_SIMILARITY_MATCH_THRESHOLD:
                        result['issues'].append({
                            'type': 'possible_duplicate',
                            'message': f'发现高度相似的车辆: {similar["plate_number"]}',
                            'similar_plate': similar['plate_number'],
                            'similarity': similar['similarity']
                        })
            
            if len(result['issues']) == 0 and confidence >= AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD:
                result['is_valid'] = True
            
            return result
            
        except Exception as e:
            logger.error(f"Error in verify_plate_recognition: {str(e)}")
            result['issues'].append({
                'type': 'system_error',
                'message': '验证过程中发生系统错误'
            })
            return result
    
    @staticmethod
    def _find_similar_vehicles(
        plate: str,
        lot_id: str,
        threshold: float = 0.7
    ) -> List[Dict]:
        similar = []
        
        try:
            variants = generate_plate_variants(plate)
            
            active_orders = ParkingOrder.query.filter_by(
                lot_id=lot_id,
                status='active'
            ).all()
            
            for order in active_orders:
                if order.plate_number == plate:
                    continue
                
                similarity = calculate_plate_similarity(plate, order.plate_number)
                
                if similarity >= threshold:
                    similar.append({
                        'plate_number': order.plate_number,
                        'similarity': similarity,
                        'order_id': order.id,
                        'entry_time': order.entry_time.isoformat() if order.entry_time else None
                    })
            
            return sorted(similar, key=lambda x: x['similarity'], reverse=True)
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _find_similar_vehicles: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in _find_similar_vehicles: {str(e)}")
            return []
    
    @staticmethod
    def detect_abnormal_behavior(
        order_id: str,
        behavior_type: str,
        details: Dict = None,
        risk_level: str = 'low'
    ) -> Dict:
        result = {
            'success': False,
            'error': None,
            'behavior_id': None,
            'risk_level': 'low',
            'recent_count': 0
        }
        
        try:
            if behavior_type not in AntiEvasionService.BEHAVIOR_TYPES:
                result['error'] = f'无效的行为类型: {behavior_type}'
                return result
            
            order = ParkingOrder.query.filter_by(id=order_id).first()
            if not order:
                result['error'] = '订单不存在'
                return result
            
            behavior = AbnormalBehavior(
                id=generate_id('AB'),
                order_id=order_id,
                vehicle_id=order.vehicle_id,
                plate_number=order.plate_number,
                lot_id=order.lot_id,
                behavior_type=behavior_type,
                details=details or {},
                detected_at=datetime.utcnow(),
                status='pending',
                risk_level=risk_level
            )
            
            db.session.add(behavior)
            
            today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            
            recent_behaviors = AbnormalBehavior.query.filter(
                AbnormalBehavior.plate_number == order.plate_number,
                AbnormalBehavior.detected_at >= today_start
            ).count()
            
            result['recent_count'] = recent_behaviors
            
            if recent_behaviors >= AntiEvasionService.SUSPICIOUS_BEHAVIOR_THRESHOLD:
                result['risk_level'] = 'high'
                behavior.risk_level = 'high'
                AntiEvasionService._handle_high_risk_behavior(order, behavior)
            elif recent_behaviors >= 2:
                result['risk_level'] = 'medium'
                behavior.risk_level = 'medium'
            
            try:
                db.session.commit()
                result['success'] = True
                result['behavior_id'] = behavior.id
                logger.info(f"Abnormal behavior detected: {behavior.id}, type: {behavior_type}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit abnormal behavior: {str(e)}")
                db.session.rollback()
                result['error'] = '记录异常行为失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in detect_abnormal_behavior: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in detect_abnormal_behavior: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def _handle_high_risk_behavior(order: ParkingOrder, behavior: AbnormalBehavior):
        try:
            is_blacklisted = Blacklist.query.filter_by(
                plate_number=order.plate_number,
                is_active=True
            ).first()
            
            if not is_blacklisted:
                now = datetime.utcnow()
                
                try:
                    expire_date = add_days_safe(now, AntiEvasionService.BLACKLIST_AUTO_DURATION_DAYS).date()
                except Exception:
                    expire_date = now.date().replace(
                        year=now.year + 1
                    )
                
                blacklist = Blacklist(
                    id=generate_id('BL'),
                    plate_number=order.plate_number,
                    vehicle_id=order.vehicle_id,
                    reason=f'多次异常行为: {AntiEvasionService.BEHAVIOR_TYPES.get(behavior.behavior_type, behavior.behavior_type)}',
                    level='medium',
                    source='auto_detection',
                    effective_date=now.date(),
                    expire_date=expire_date,
                    is_active=True
                )
                
                db.session.add(blacklist)
                
                cache_key = f'blacklist:{order.plate_number}'
                try:
                    redis_client.setex(
                        cache_key,
                        86400,
                        json.dumps({
                            'is_blacklisted': True,
                            'level': 'medium',
                            'reason': blacklist.reason
                        })
                    )
                except RedisError as e:
                    logger.warning(f"Redis cache error: {str(e)}")
                
                audit_log = AuditLog(
                    id=generate_id('AL'),
                    user_id='system',
                    action='auto_blacklist',
                    resource_type='blacklist',
                    resource_id=blacklist.id,
                    details={
                        'plate_number': order.plate_number,
                        'behavior_type': behavior.behavior_type,
                        'reason': blacklist.reason
                    },
                    risk_level='high',
                    created_at=datetime.utcnow()
                )
                db.session.add(audit_log)
                
                logger.warning(f"Vehicle auto-blacklisted: {order.plate_number}, reason: {blacklist.reason}")
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in _handle_high_risk_behavior: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error in _handle_high_risk_behavior: {str(e)}")
    
    @staticmethod
    def check_blacklist(plate_number: str, lot_id: str = None) -> Dict:
        result = {
            'is_blacklisted': False,
            'level': None,
            'reason': None,
            'from_cache': False
        }
        
        try:
            plate_normalized = normalize_plate(plate_number)
            
            cache_key = f'blacklist:{plate_normalized}'
            
            try:
                cached = redis_client.get(cache_key)
                if cached:
                    cached_data = safe_json_loads(cached)
                    if cached_data.get('is_blacklisted'):
                        result.update({
                            'is_blacklisted': True,
                            'level': cached_data.get('level', 'medium'),
                            'reason': cached_data.get('reason'),
                            'from_cache': True
                        })
                        return result
            except RedisError as e:
                logger.warning(f"Redis cache error in check_blacklist: {str(e)}")
            
            query = Blacklist.query.filter_by(
                plate_number=plate_normalized,
                is_active=True
            )
            
            if lot_id:
                query = query.filter(
                    (Blacklist.lot_id == lot_id) | (Blacklist.lot_id.is_(None))
                )
            
            blacklist = query.first()
            
            if blacklist:
                now = datetime.utcnow().date()
                
                if blacklist.effective_date and blacklist.effective_date > now:
                    result['is_blacklisted'] = False
                    return result
                
                if blacklist.expire_date and blacklist.expire_date < now:
                    blacklist.is_active = False
                    try:
                        db.session.commit()
                    except SQLAlchemyError:
                        db.session.rollback()
                    
                    result['is_blacklisted'] = False
                    return result
                
                result.update({
                    'is_blacklisted': True,
                    'level': blacklist.level,
                    'reason': blacklist.reason,
                    'effective_date': blacklist.effective_date.isoformat() if blacklist.effective_date else None,
                    'expire_date': blacklist.expire_date.isoformat() if blacklist.expire_date else None,
                    'from_cache': False
                })
                
                try:
                    redis_client.setex(cache_key, 3600, json.dumps({
                        'is_blacklisted': True,
                        'level': blacklist.level,
                        'reason': blacklist.reason
                    }))
                except RedisError:
                    pass
                
                return result
            
            try:
                redis_client.setex(cache_key, 3600, json.dumps({'is_blacklisted': False}))
            except RedisError:
                pass
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in check_blacklist: {str(e)}")
            return result
        except Exception as e:
            logger.error(f"Unexpected error in check_blacklist: {str(e)}")
            return result
    
    @staticmethod
    def verify_entry_exit_consistency(
        entry_plate: str,
        exit_plate: str,
        entry_time: datetime,
        exit_time: datetime,
        lot_id: str
    ) -> Dict:
        result = {
            'is_consistent': True,
            'issues': [],
            'risk_assessment': 'low'
        }
        
        try:
            entry_normalized = normalize_plate(entry_plate)
            exit_normalized = normalize_plate(exit_plate)
            
            similarity = calculate_plate_similarity(entry_normalized, exit_normalized)
            
            if similarity < AntiEvasionService.PLATE_SIMILARITY_MATCH_THRESHOLD:
                result['is_consistent'] = False
                result['issues'].append({
                    'type': 'plate_mismatch',
                    'message': f'入场车牌({entry_plate})与出场车牌({exit_plate})不匹配',
                    'entry_plate': entry_normalized,
                    'exit_plate': exit_normalized,
                    'similarity': similarity
                })
                
                if similarity < AntiEvasionService.PLATE_SIMILARITY_WARNING_THRESHOLD:
                    result['risk_assessment'] = 'high'
                else:
                    result['risk_assessment'] = 'medium'
            
            if exit_time < entry_time:
                result['is_consistent'] = False
                result['issues'].append({
                    'type': 'time_inversion',
                    'message': '出场时间早于入场时间',
                    'entry_time': entry_time.isoformat(),
                    'exit_time': exit_time.isoformat()
                })
                result['risk_assessment'] = 'medium'
            
            duration_minutes = (exit_time - entry_time).total_seconds() / 60
            
            if duration_minutes < 2:
                result['issues'].append({
                    'type': 'suspicious_duration',
                    'message': f'停车时长{duration_minutes:.1f}分钟异常短暂',
                    'duration_minutes': duration_minutes
                })
                if result['risk_assessment'] == 'low':
                    result['risk_assessment'] = 'medium'
            
            if result['issues']:
                AntiEvasionService.detect_abnormal_behavior(
                    order_id=None,
                    behavior_type='plate_mismatch' if similarity < AntiEvasionService.PLATE_SIMILARITY_MATCH_THRESHOLD else 'suspicious_activity',
                    details={
                        'entry_plate': entry_plate,
                        'exit_plate': exit_plate,
                        'similarity': similarity,
                        'duration_minutes': duration_minutes,
                        'lot_id': lot_id
                    },
                    risk_level=result['risk_assessment']
                )
            
            return result
            
        except Exception as e:
            logger.error(f"Error in verify_entry_exit_consistency: {str(e)}")
            result['is_consistent'] = False
            result['issues'].append({
                'type': 'system_error',
                'message': '一致性校验失败'
            })
            return result
    
    @staticmethod
    def release_blacklist(
        plate_number: str,
        reason: str = None,
        released_by: str = None
    ) -> Dict:
        result = {
            'success': False,
            'error': None
        }
        
        try:
            plate_normalized = normalize_plate(plate_number)
            
            blacklist = Blacklist.query.filter_by(
                plate_number=plate_normalized,
                is_active=True
            ).first()
            
            if not blacklist:
                result['error'] = '未找到有效的黑名单记录'
                return result
            
            blacklist.is_active = False
            blacklist.release_reason = reason or '手动解除'
            blacklist.released_by = released_by
            blacklist.released_at = datetime.utcnow()
            
            cache_key = f'blacklist:{plate_normalized}'
            try:
                redis_client.delete(cache_key)
            except RedisError as e:
                logger.warning(f"Redis cache error: {str(e)}")
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id=released_by or 'system',
                action='release_blacklist',
                resource_type='blacklist',
                resource_id=blacklist.id,
                details={
                    'plate_number': plate_normalized,
                    'release_reason': blacklist.release_reason
                },
                risk_level='low',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            
            try:
                db.session.commit()
                result['success'] = True
                result['plate_number'] = plate_number
                result['release_reason'] = blacklist.release_reason
                logger.info(f"Blacklist released: {plate_number}")
            except SQLAlchemyError as e:
                logger.error(f"Failed to commit blacklist release: {str(e)}")
                db.session.rollback()
                result['error'] = '解除黑名单失败'
            
            return result
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in release_blacklist: {str(e)}")
            db.session.rollback()
            result['error'] = '系统错误，请稍后重试'
            return result
        except Exception as e:
            logger.error(f"Unexpected error in release_blacklist: {str(e)}")
            result['error'] = '系统错误，请稍后重试'
            return result
    
    @staticmethod
    def get_suspicious_vehicles(
        lot_id: str = None,
        limit: int = 100,
        status: str = 'pending'
    ) -> List[Dict]:
        try:
            query = AbnormalBehavior.query.filter_by(status=status)
            
            if lot_id:
                query = query.filter_by(lot_id=lot_id)
            
            behaviors = query.order_by(AbnormalBehavior.detected_at.desc()).limit(limit).all()
            
            return [
                {
                    'id': b.id,
                    'order_id': b.order_id,
                    'vehicle_id': b.vehicle_id,
                    'plate_number': b.plate_number,
                    'behavior_type': b.behavior_type,
                    'behavior_name': AntiEvasionService.BEHAVIOR_TYPES.get(b.behavior_type, b.behavior_type),
                    'risk_level': b.risk_level,
                    'detected_at': b.detected_at.isoformat() if b.detected_at else None,
                    'status': b.status,
                    'details': b.details
                }
                for b in behaviors
            ]
            
        except SQLAlchemyError as e:
            logger.error(f"Database error in get_suspicious_vehicles: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in get_suspicious_vehicles: {str(e)}")
            return []
