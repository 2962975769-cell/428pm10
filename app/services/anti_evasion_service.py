from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional
import json
import logging

from app.extensions import db, redis_client
from app.models import (
    Vehicle, ParkingOrder, Blacklist, 
    AbnormalBehavior, ParkingSpace, ParkingLot
)
from app.utils.plate_recognition import (
    validate_plate, correct_plate, calculate_plate_similarity, generate_plate_variants
)
from app.utils.helpers import generate_id

logger = logging.getLogger(__name__)

class AntiEvasionService:
    PLATE_CONFIDENCE_THRESHOLD = 0.85
    SUSPICIOUS_BEHAVIOR_THRESHOLD = 3
    BLACKLIST_AUTO_DURATION_DAYS = 30
    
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
            'suggestions': []
        }
        
        if confidence < AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD:
            result['issues'].append({
                'type': 'low_confidence',
                'message': f'识别置信度{confidence:.2f}低于阈值{AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD}'
            })
        
        is_valid, validation_issues = validate_plate(raw_plate)
        if not is_valid:
            result['issues'].extend(validation_issues)
        
        corrected = correct_plate(raw_plate)
        result['corrected_plate'] = corrected
        
        if corrected != raw_plate.upper().replace(' ', ''):
            result['suggestions'].append({
                'original': raw_plate,
                'corrected': corrected,
                'similarity': calculate_plate_similarity(raw_plate, corrected)
            })
        
        similar_vehicles = AntiEvasionService._find_similar_vehicles(corrected, lot_id)
        if similar_vehicles:
            result['similar_vehicles'] = similar_vehicles
        
        if len(result['issues']) == 0 and confidence >= AntiEvasionService.PLATE_CONFIDENCE_THRESHOLD:
            result['is_valid'] = True
        
        return result
    
    @staticmethod
    def _find_similar_vehicles(plate: str, lot_id: str, threshold: float = 0.8) -> List[Dict]:
        similar = []
        variants = generate_plate_variants(plate)
        
        active_orders = ParkingOrder.query.filter_by(
            lot_id=lot_id,
            status='active'
        ).all()
        
        for order in active_orders:
            similarity = calculate_plate_similarity(plate, order.plate_number)
            if similarity >= threshold and order.plate_number != plate:
                similar.append({
                    'plate_number': order.plate_number,
                    'similarity': similarity,
                    'order_id': order.id,
                    'entry_time': order.entry_time.isoformat() if order.entry_time else None
                })
        
        return sorted(similar, key=lambda x: x['similarity'], reverse=True)
    
    @staticmethod
    def detect_abnormal_behavior(order_id: str, behavior_type: str, details: Dict = None) -> Dict:
        order = ParkingOrder.query.get(order_id)
        if not order:
            return {'error': 'Order not found', 'status': 'failed'}
        
        behavior = AbnormalBehavior(
            id=generate_id('AB'),
            order_id=order_id,
            vehicle_id=order.vehicle_id,
            lot_id=order.lot_id,
            behavior_type=behavior_type,
            details=details or {},
            detected_at=datetime.utcnow(),
            status='pending'
        )
        
        db.session.add(behavior)
        
        recent_behaviors = AbnormalBehavior.query.filter(
            AbnormalBehavior.vehicle_id == order.vehicle_id,
            AbnormalBehavior.detected_at >= datetime.utcnow().replace(hour=0, minute=0, second=0)
        ).count()
        
        risk_level = 'low'
        if recent_behaviors >= AntiEvasionService.SUSPICIOUS_BEHAVIOR_THRESHOLD:
            risk_level = 'high'
            behavior.risk_level = 'high'
            AntiEvasionService._handle_high_risk_behavior(order, behavior)
        elif recent_behaviors >= 2:
            risk_level = 'medium'
            behavior.risk_level = 'medium'
        
        db.session.commit()
        
        return {
            'behavior_id': behavior.id,
            'risk_level': risk_level,
            'recent_count': recent_behaviors,
            'status': 'recorded'
        }
    
    @staticmethod
    def _handle_high_risk_behavior(order: ParkingOrder, behavior: AbnormalBehavior):
        is_blacklisted = Blacklist.query.filter_by(
            plate_number=order.plate_number,
            is_active=True
        ).first()
        
        if not is_blacklisted:
            blacklist = Blacklist(
                id=generate_id('BL'),
                plate_number=order.plate_number,
                reason=f'多次异常行为: {behavior.behavior_type}',
                level='medium',
                source='auto_detection',
                effective_date=datetime.utcnow().date(),
                expire_date=datetime.utcnow().date().replace(
                    day=datetime.utcnow().day + AntiEvasionService.BLACKLIST_AUTO_DURATION_DAYS
                ),
                is_active=True
            )
            db.session.add(blacklist)
            
            cache_key = f'blacklist:{order.plate_number}'
            redis_client.setex(
                cache_key,
                86400,
                json.dumps({
                    'is_blacklisted': True,
                    'level': 'medium',
                    'reason': blacklist.reason
                })
            )
    
    @staticmethod
    def check_blacklist(plate_number: str, lot_id: str = None) -> Dict:
        cache_key = f'blacklist:{plate_number}'
        cached = redis_client.get(cache_key)
        
        if cached:
            result = json.loads(cached)
            if result.get('is_blacklisted'):
                return {
                    'is_blacklisted': True,
                    'level': result.get('level', 'medium'),
                    'reason': result.get('reason'),
                    'from_cache': True
                }
        
        query = Blacklist.query.filter_by(
            plate_number=plate_number.upper(),
            is_active=True
        )
        
        if lot_id:
            query = query.filter(
                (Blacklist.lot_id == lot_id) | (Blacklist.lot_id.is_(None))
            )
        
        blacklist = query.first()
        
        if blacklist:
            result = {
                'is_blacklisted': True,
                'level': blacklist.level,
                'reason': blacklist.reason,
                'effective_date': blacklist.effective_date.isoformat() if blacklist.effective_date else None,
                'expire_date': blacklist.expire_date.isoformat() if blacklist.expire_date else None,
                'from_cache': False
            }
            
            redis_client.setex(cache_key, 3600, json.dumps({
                'is_blacklisted': True,
                'level': blacklist.level,
                'reason': blacklist.reason
            }))
            
            return result
        
        redis_client.setex(cache_key, 3600, json.dumps({'is_blacklisted': False}))
        
        return {'is_blacklisted': False}
    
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
        
        similarity = calculate_plate_similarity(entry_plate, exit_plate)
        
        if similarity < 0.9:
            result['is_consistent'] = False
            result['issues'].append({
                'type': 'plate_mismatch',
                'message': f'入场车牌({entry_plate})与出场车牌({exit_plate})不匹配',
                'similarity': similarity
            })
            
            if similarity < 0.7:
                result['risk_assessment'] = 'high'
            else:
                result['risk_assessment'] = 'medium'
        
        duration = (exit_time - entry_time).total_seconds() / 60
        
        if duration < 2:
            result['issues'].append({
                'type': 'suspicious_duration',
                'message': f'停车时长{duration:.1f}分钟异常短暂',
                'duration_minutes': duration
            })
            result['risk_assessment'] = 'medium' if result['risk_assessment'] == 'low' else result['risk_assessment']
        
        if result['issues']:
            AntiEvasionService.detect_abnormal_behavior(
                order_id=None,
                behavior_type='plate_mismatch' if similarity < 0.9 else 'suspicious_activity',
                details={
                    'entry_plate': entry_plate,
                    'exit_plate': exit_plate,
                    'similarity': similarity,
                    'duration_minutes': duration,
                    'lot_id': lot_id
                }
            )
        
        return result
    
    @staticmethod
    def release_blacklist(plate_number: str, reason: str = None) -> Dict:
        blacklist = Blacklist.query.filter_by(
            plate_number=plate_number.upper(),
            is_active=True
        ).first()
        
        if not blacklist:
            return {'error': 'Blacklist record not found', 'status': 'failed'}
        
        blacklist.is_active = False
        blacklist.release_reason = reason or '手动解除'
        blacklist.released_at = datetime.utcnow()
        
        cache_key = f'blacklist:{plate_number}'
        redis_client.delete(cache_key)
        
        db.session.commit()
        
        return {
            'status': 'released',
            'plate_number': plate_number,
            'release_reason': blacklist.release_reason
        }
    
    @staticmethod
    def get_suspicious_vehicles(lot_id: str = None, limit: int = 100) -> List[Dict]:
        query = AbnormalBehavior.query.filter_by(status='pending')
        
        if lot_id:
            query = query.filter_by(lot_id=lot_id)
        
        behaviors = query.order_by(AbnormalBehavior.detected_at.desc()).limit(limit).all()
        
        return [
            {
                'id': b.id,
                'order_id': b.order_id,
                'vehicle_id': b.vehicle_id,
                'behavior_type': b.behavior_type,
                'risk_level': b.risk_level,
                'detected_at': b.detected_at.isoformat(),
                'details': b.details
            }
            for b in behaviors
        ]
