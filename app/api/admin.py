from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List
import logging

from app.extensions import db, redis_client, redis_delete, redis_setex
from app.models import (
    ParkingLot, ParkingZone, ParkingSpace,
    Vehicle, ParkingOrder,
    PaymentTransaction, Invoice,
    User, Member, Blacklist,
    SystemLog, AuditLog, DisasterRecovery,
    PricingRule, ZonePricing,
    AbnormalBehavior, RecoveryRecord, Reconciliation
)
from app.utils.helpers import generate_id, validate_phone, validate_email
from app.utils.plate_recognition import validate_plate
from app.services.recovery_service import RecoveryService
from app.services.reconciliation_service import ReconciliationService

logger = logging.getLogger(__name__)

admin_bp = Blueprint('admin_v1', __name__)


def is_admin(user_id: str) -> bool:
    try:
        user = User.query.get(user_id)
        if not user:
            return False
        return user.role in ['admin', 'super_admin']
    except Exception as e:
        logger.error(f'Error checking admin role: {str(e)}')
        return False


def admin_required(f):
    from functools import wraps
    @wraps(f)
    @jwt_required()
    def decorated_function(*args, **kwargs):
        user_id = get_jwt_identity()
        if not is_admin(user_id):
            return jsonify({
                'error': 'Admin privileges required',
                'status': 'forbidden'
            }), 403
        return f(*args, **kwargs)
    return decorated_function


@admin_bp.route('/health', methods=['GET'])
def health_check():
    return jsonify({'status': 'healthy', 'version': '1.0.0'}), 200


@admin_bp.route('/stats', methods=['GET'])
@admin_required
def get_dashboard_stats():
    try:
        today = datetime.utcnow().date()
        start_of_day = datetime.combine(today, datetime.min.time())
        end_of_day = datetime.combine(today + timedelta(days=1), datetime.min.time())
        
        today_orders = ParkingOrder.query.filter(
            ParkingOrder.entry_time >= start_of_day,
            ParkingOrder.entry_time < end_of_day
        ).count()
        
        active_orders = ParkingOrder.query.filter_by(status='active').count()
        
        today_transactions = PaymentTransaction.query.filter(
            PaymentTransaction.paid_at >= start_of_day,
            PaymentTransaction.paid_at < end_of_day,
            PaymentTransaction.status == 'success'
        ).all()
        
        today_revenue = sum(t.final_amount for t in today_transactions)
        
        total_blacklist = Blacklist.query.filter_by(is_active=True).count()
        
        pending_recoveries = RecoveryRecord.query.filter(
            RecoveryRecord.status.in_(['pending', 'processing'])
        ).count()
        
        available_spaces = ParkingSpace.query.filter_by(status='available').count()
        total_spaces = ParkingSpace.query.count()
        
        return jsonify({
            'today_orders': today_orders,
            'active_orders': active_orders,
            'today_revenue': float(today_revenue),
            'total_blacklist': total_blacklist,
            'pending_recoveries': pending_recoveries,
            'parking_occupancy': {
                'available': available_spaces,
                'total': total_spaces,
                'occupied': total_spaces - available_spaces
            }
        }), 200
        
    except Exception as e:
        logger.error(f'Error getting dashboard stats: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve dashboard statistics',
            'status': 'failed'
        }), 500


@admin_bp.route('/parking-lots', methods=['GET'])
@admin_required
def list_parking_lots():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        pagination = ParkingLot.query.paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'parking_lots': [lot.to_dict() for lot in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing parking lots: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve parking lots',
            'status': 'failed'
        }), 500


@admin_bp.route('/parking-lots', methods=['POST'])
@admin_required
def create_parking_lot():
    try:
        data = request.get_json()
        
        name = data.get('name')
        address = data.get('address')
        total_spaces = data.get('total_spaces')
        contact_phone = data.get('contact_phone')
        manager_id = data.get('manager_id')
        
        if not all([name, address, total_spaces]):
            return jsonify({
                'error': 'name, address, and total_spaces are required',
                'status': 'failed'
            }), 400
        
        if contact_phone and not validate_phone(contact_phone):
            return jsonify({
                'error': 'Invalid phone number format',
                'status': 'failed'
            }), 400
        
        parking_lot = ParkingLot(
            id=generate_id('PL'),
            name=name,
            address=address,
            total_spaces=total_spaces,
            available_spaces=total_spaces,
            contact_phone=contact_phone,
            manager_id=manager_id,
            status='active',
            created_at=datetime.utcnow()
        )
        
        db.session.add(parking_lot)
        db.session.commit()
        
        logger.info(f'Admin created parking lot: {parking_lot.id}')
        
        return jsonify({
            'status': 'success',
            'parking_lot': parking_lot.to_dict()
        }), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error creating parking lot: {str(e)}')
        return jsonify({
            'error': 'Failed to create parking lot',
            'status': 'failed'
        }), 500


@admin_bp.route('/parking-lots/<lot_id>', methods=['PUT'])
@admin_required
def update_parking_lot(lot_id):
    try:
        parking_lot = ParkingLot.query.get(lot_id)
        if not parking_lot:
            return jsonify({
                'error': 'Parking lot not found',
                'status': 'failed'
            }), 404
        
        data = request.get_json()
        
        if 'name' in data:
            parking_lot.name = data['name']
        if 'address' in data:
            parking_lot.address = data['address']
        if 'contact_phone' in data:
            if data['contact_phone'] and not validate_phone(data['contact_phone']):
                return jsonify({
                    'error': 'Invalid phone number format',
                    'status': 'failed'
                }), 400
            parking_lot.contact_phone = data['contact_phone']
        if 'status' in data:
            parking_lot.status = data['status']
        
        parking_lot.updated_at = datetime.utcnow()
        db.session.commit()
        
        logger.info(f'Admin updated parking lot: {lot_id}')
        
        return jsonify({
            'status': 'success',
            'parking_lot': parking_lot.to_dict()
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error updating parking lot: {str(e)}')
        return jsonify({
            'error': 'Failed to update parking lot',
            'status': 'failed'
        }), 500


@admin_bp.route('/blacklist', methods=['GET'])
@admin_required
def list_blacklist():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        is_active = request.args.get('is_active', None)
        
        query = Blacklist.query
        
        if is_active is not None:
            query = query.filter_by(is_active=is_active.lower() == 'true')
        
        pagination = query.order_by(Blacklist.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'blacklist': [item.to_dict() for item in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing blacklist: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve blacklist',
            'status': 'failed'
        }), 500


@admin_bp.route('/blacklist', methods=['POST'])
@admin_required
def add_to_blacklist():
    try:
        data = request.get_json()
        
        plate_number = data.get('plate_number')
        reason = data.get('reason')
        level = data.get('level', 1)
        notes = data.get('notes')
        expiry_days = data.get('expiry_days', 30)
        
        if not all([plate_number, reason]):
            return jsonify({
                'error': 'plate_number and reason are required',
                'status': 'failed'
            }), 400
        
        if not validate_plate(plate_number):
            return jsonify({
                'error': 'Invalid plate number format',
                'status': 'failed'
            }), 400
        
        existing = Blacklist.query.filter_by(
            plate_number=plate_number.upper(),
            is_active=True
        ).first()
        
        if existing:
            return jsonify({
                'error': 'Vehicle is already in blacklist',
                'status': 'failed'
            }), 400
        
        blacklist = Blacklist(
            id=generate_id('BL'),
            plate_number=plate_number.upper(),
            reason=reason,
            level=level,
            notes=notes,
            added_by=get_jwt_identity(),
            is_active=True,
            expiry_date=datetime.utcnow() + timedelta(days=expiry_days),
            created_at=datetime.utcnow()
        )
        
        db.session.add(blacklist)
        db.session.commit()
        
        cache_key = f'blacklist:{plate_number.upper()}'
        redis_delete(cache_key)
        
        logger.info(f'Admin added to blacklist: {plate_number}')
        
        return jsonify({
            'status': 'success',
            'blacklist': blacklist.to_dict()
        }), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error adding to blacklist: {str(e)}')
        return jsonify({
            'error': 'Failed to add to blacklist',
            'status': 'failed'
        }), 500


@admin_bp.route('/blacklist/<blacklist_id>', methods=['DELETE'])
@admin_required
def remove_from_blacklist(blacklist_id):
    try:
        blacklist = Blacklist.query.get(blacklist_id)
        if not blacklist:
            return jsonify({
                'error': 'Blacklist entry not found',
                'status': 'failed'
            }), 404
        
        blacklist.is_active = False
        blacklist.removed_by = get_jwt_identity()
        blacklist.removed_at = datetime.utcnow()
        
        db.session.commit()
        
        cache_key = f'blacklist:{blacklist.plate_number}'
        redis_delete(cache_key)
        
        logger.info(f'Admin removed from blacklist: {blacklist.plate_number}')
        
        return jsonify({
            'status': 'success',
            'message': 'Blacklist entry removed successfully'
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error removing from blacklist: {str(e)}')
        return jsonify({
            'error': 'Failed to remove from blacklist',
            'status': 'failed'
        }), 500


@admin_bp.route('/recovery', methods=['GET'])
@admin_required
def list_recovery_records():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        status = request.args.get('status')
        
        result = RecoveryService.get_pending_recoveries(
            status=status,
            page=page,
            per_page=per_page
        )
        
        return jsonify(result), 200
        
    except Exception as e:
        logger.error(f'Error listing recovery records: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve recovery records',
            'status': 'failed'
        }), 500


@admin_bp.route('/recovery/<recovery_id>/escalate', methods=['POST'])
@admin_required
def escalate_recovery(recovery_id):
    try:
        data = request.get_json()
        level = data.get('level')
        
        if level == 2:
            result = RecoveryService.escalate_to_level_2(recovery_id)
        elif level == 3:
            result = RecoveryService.escalate_to_level_3(recovery_id)
        else:
            return jsonify({
                'error': 'Invalid escalation level',
                'status': 'failed'
            }), 400
        
        if result.get('error'):
            return jsonify(result), 400
        
        logger.info(f'Admin escalated recovery {recovery_id} to level {level}')
        
        return jsonify(result), 200
        
    except Exception as e:
        logger.error(f'Error escalating recovery: {str(e)}')
        return jsonify({
            'error': 'Failed to escalate recovery',
            'status': 'failed'
        }), 500


@admin_bp.route('/reconciliation', methods=['GET'])
@admin_required
def list_reconciliations():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        pagination = Reconciliation.query.order_by(
            Reconciliation.created_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            'reconciliations': [r.to_dict() for r in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing reconciliations: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve reconciliations',
            'status': 'failed'
        }), 500


@admin_bp.route('/reconciliation/unmatched', methods=['GET'])
@admin_required
def get_unmatched_transactions():
    try:
        result = ReconciliationService.get_unmatched_transactions()
        return jsonify({
            'unmatched': result,
            'count': len(result)
        }), 200
        
    except Exception as e:
        logger.error(f'Error getting unmatched transactions: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve unmatched transactions',
            'status': 'failed'
        }), 500


@admin_bp.route('/reconciliation/<transaction_id>/resolve', methods=['POST'])
@admin_required
def resolve_unmatched_transaction(transaction_id):
    try:
        data = request.get_json()
        resolution = data.get('resolution')
        notes = data.get('notes')
        
        if not resolution:
            return jsonify({
                'error': 'resolution is required',
                'status': 'failed'
            }), 400
        
        result = ReconciliationService.resolve_unmatched_transaction(
            transaction_id=transaction_id,
            resolution=resolution,
            resolved_by=get_jwt_identity(),
            notes=notes
        )
        
        if result.get('error'):
            return jsonify(result), 404
        
        logger.info(f'Admin resolved transaction {transaction_id}')
        
        return jsonify(result), 200
        
    except Exception as e:
        logger.error(f'Error resolving transaction: {str(e)}')
        return jsonify({
            'error': 'Failed to resolve transaction',
            'status': 'failed'
        }), 500


@admin_bp.route('/audit-log', methods=['GET'])
@admin_required
def list_audit_logs():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        risk_level = request.args.get('risk_level')
        action = request.args.get('action')
        
        query = AuditLog.query
        
        if risk_level:
            query = query.filter_by(risk_level=risk_level)
        if action:
            query = query.filter_by(action=action)
        
        pagination = query.order_by(AuditLog.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'audit_logs': [log.to_dict() for log in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing audit logs: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve audit logs',
            'status': 'failed'
        }), 500


@admin_bp.route('/users', methods=['GET'])
@admin_required
def list_users():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        role = request.args.get('role')
        
        query = User.query
        
        if role:
            query = query.filter_by(role=role)
        
        pagination = query.order_by(User.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'users': [u.to_dict() for u in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing users: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve users',
            'status': 'failed'
        }), 500


@admin_bp.route('/users/<user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({
                'error': 'User not found',
                'status': 'failed'
            }), 404
        
        data = request.get_json()
        
        if 'role' in data:
            valid_roles = ['user', 'admin', 'super_admin']
            if data['role'] not in valid_roles:
                return jsonify({
                    'error': f'Invalid role. Must be one of: {valid_roles}',
                    'status': 'failed'
                }), 400
            user.role = data['role']
        
        if 'is_active' in data:
            user.is_active = data['is_active']
        
        user.updated_at = datetime.utcnow()
        db.session.commit()
        
        logger.info(f'Admin updated user: {user_id}')
        
        return jsonify({
            'status': 'success',
            'user': user.to_dict()
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error updating user: {str(e)}')
        return jsonify({
            'error': 'Failed to update user',
            'status': 'failed'
        }), 500


@admin_bp.route('/pricing-rules', methods=['GET'])
@admin_required
def list_pricing_rules():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        pagination = PricingRule.query.order_by(
            PricingRule.created_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            'pricing_rules': [r.to_dict() for r in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }), 200
        
    except Exception as e:
        logger.error(f'Error listing pricing rules: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve pricing rules',
            'status': 'failed'
        }), 500


@admin_bp.route('/pricing-rules', methods=['POST'])
@admin_required
def create_pricing_rule():
    try:
        data = request.get_json()
        
        name = data.get('name')
        vehicle_type = data.get('vehicle_type', 'car')
        hourly_rate = Decimal(str(data.get('hourly_rate', '10.0')))
        daily_cap = Decimal(str(data.get('daily_cap', '100.0')))
        free_minutes = data.get('free_minutes', 30)
        is_peak = data.get('is_peak', False)
        peak_multiplier = Decimal(str(data.get('peak_multiplier', '1.5')))
        
        if not name:
            return jsonify({
                'error': 'name is required',
                'status': 'failed'
            }), 400
        
        pricing_rule = PricingRule(
            id=generate_id('PR'),
            name=name,
            vehicle_type=vehicle_type,
            hourly_rate=hourly_rate,
            daily_cap=daily_cap,
            free_minutes=free_minutes,
            is_peak=is_peak,
            peak_multiplier=peak_multiplier,
            is_active=True,
            created_at=datetime.utcnow()
        )
        
        db.session.add(pricing_rule)
        db.session.commit()
        
        logger.info(f'Admin created pricing rule: {pricing_rule.id}')
        
        return jsonify({
            'status': 'success',
            'pricing_rule': pricing_rule.to_dict()
        }), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f'Error creating pricing rule: {str(e)}')
        return jsonify({
            'error': 'Failed to create pricing rule',
            'status': 'failed'
        }), 500


@admin_bp.route('/alerts', methods=['GET'])
@admin_required
def get_alerts():
    try:
        alerts = []
        
        unmatched = ReconciliationService.get_unmatched_transactions()
        if len(unmatched) > 10:
            alerts.append({
                'type': 'high_unmatched',
                'severity': 'high',
                'message': f'存在{len(unmatched)}笔未对账交易，超过阈值',
                'count': len(unmatched)
            })
        
        threshold_alerts = ReconciliationService.check_threshold_alerts()
        alerts.extend(threshold_alerts)
        
        pending_escalations = RecoveryRecord.query.filter(
            RecoveryRecord.status == 'pending',
            RecoveryRecord.created_at < datetime.utcnow() - timedelta(days=3)
        ).count()
        
        if pending_escalations > 5:
            alerts.append({
                'type': 'pending_escalations',
                'severity': 'medium',
                'message': f'有{pending_escalations}笔追缴记录等待升级处理',
                'count': pending_escalations
            })
        
        return jsonify({
            'alerts': alerts,
            'count': len(alerts)
        }), 200
        
    except Exception as e:
        logger.error(f'Error getting alerts: {str(e)}')
        return jsonify({
            'error': 'Failed to retrieve alerts',
            'status': 'failed'
        }), 500
