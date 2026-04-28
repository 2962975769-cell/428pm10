from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.services.billing_service import BillingService
from app.services.parking_service import ParkingService
from app.services.anti_evasion_service import AntiEvasionService
from app.utils.helpers import generate_id

api_bp = Blueprint('api_v1', __name__)

@api_bp.route('/health', methods=['GET'])
def health_check():
    return jsonify({'status': 'healthy', 'version': '1.0.0'}), 200

@api_bp.route('/parking/entry', methods=['POST'])
def vehicle_entry():
    data = request.get_json()
    
    plate_number = data.get('plate_number')
    lot_id = data.get('lot_id')
    confidence = data.get('confidence', 1.0)
    
    if not plate_number or not lot_id:
        return jsonify({'error': 'plate_number and lot_id are required'}), 400
    
    verification = AntiEvasionService.verify_plate_recognition(
        plate_number, confidence, lot_id
    )
    
    if not verification['is_valid']:
        return jsonify({
            'error': 'Plate verification failed',
            'issues': verification['issues'],
            'suggestions': verification['suggestions']
        }), 400
    
    blacklist_check = AntiEvasionService.check_blacklist(plate_number, lot_id)
    if blacklist_check['is_blacklisted']:
        return jsonify({
            'error': 'Vehicle is blacklisted',
            'level': blacklist_check['level'],
            'reason': blacklist_check['reason']
        }), 403
    
    result = ParkingService.process_entry(
        plate_number=verification['corrected_plate'],
        lot_id=lot_id,
        entry_time=data.get('entry_time'),
        user_id=data.get('user_id'),
        vehicle_type=data.get('vehicle_type', 'car')
    )
    
    return jsonify(result), 200 if result.get('status') == 'success' else 400

@api_bp.route('/parking/exit', methods=['POST'])
def vehicle_exit():
    data = request.get_json()
    
    plate_number = data.get('plate_number')
    lot_id = data.get('lot_id')
    confidence = data.get('confidence', 1.0)
    
    if not plate_number or not lot_id:
        return jsonify({'error': 'plate_number and lot_id are required'}), 400
    
    verification = AntiEvasionService.verify_plate_recognition(
        plate_number, confidence, lot_id
    )
    
    result = ParkingService.process_exit(
        plate_number=verification['corrected_plate'],
        lot_id=lot_id,
        exit_time=data.get('exit_time'),
        payment_method=data.get('payment_method')
    )
    
    return jsonify(result), 200 if result.get('status') == 'success' else 400

@api_bp.route('/billing/calculate/<order_id>', methods=['GET'])
@jwt_required(optional=True)
def calculate_fee(order_id):
    user_id = get_jwt_identity()
    
    result = BillingService.calculate_parking_fee(
        order_id=order_id,
        user_id=user_id
    )
    
    return jsonify(result), 200 if not result.get('error') else 400

@api_bp.route('/parking/find', methods=['GET'])
def find_vehicle():
    plate_number = request.args.get('plate_number')
    lot_id = request.args.get('lot_id')
    
    if not plate_number:
        return jsonify({'error': 'plate_number is required'}), 400
    
    from app.services.user_service import UserService
    result = UserService.find_vehicle(plate_number, lot_id)
    
    return jsonify(result), 200

@api_bp.route('/orders/<order_id>', methods=['GET'])
def get_order(order_id):
    from app.models import ParkingOrder
    
    order = ParkingOrder.query.get(order_id)
    if not order:
        return jsonify({'error': 'Order not found'}), 404
    
    return jsonify(order.to_dict()), 200

@api_bp.route('/anti-evasion/blacklist/check', methods=['GET'])
def check_blacklist():
    plate_number = request.args.get('plate_number')
    lot_id = request.args.get('lot_id')
    
    if not plate_number:
        return jsonify({'error': 'plate_number is required'}), 400
    
    result = AntiEvasionService.check_blacklist(plate_number, lot_id)
    
    return jsonify(result), 200

@api_bp.route('/payment/scan', methods=['POST'])
def scan_for_payment():
    data = request.get_json()
    
    plate_number = data.get('plate_number')
    lot_id = data.get('lot_id')
    
    if not plate_number or not lot_id:
        return jsonify({'error': 'plate_number and lot_id are required'}), 400
    
    from app.models import ParkingOrder
    
    order = ParkingOrder.query.filter_by(
        plate_number=plate_number.upper(),
        lot_id=lot_id,
        status='active'
    ).first()
    
    if not order:
        return jsonify({'error': 'Active order not found'}), 404
    
    result = BillingService.calculate_parking_fee(order.id)
    
    return jsonify({
        'order': order.to_dict(),
        'billing': result
    }), 200
