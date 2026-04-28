from datetime import datetime
from decimal import Decimal
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data
import json


class Vehicle(db.Model):
    __tablename__ = 'vehicles'

    id = db.Column(db.String(50), primary_key=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    plate_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    plate_province = db.Column(db.String(10), nullable=True)
    plate_city = db.Column(db.String(10), nullable=True)
    vehicle_type = db.Column(db.String(20), default='car')
    brand = db.Column(db.String(100), nullable=True)
    model = db.Column(db.String(100), nullable=True)
    color = db.Column(db.String(50), nullable=True)
    _vehicle_vin = db.Column('vehicle_vin', db.String(200), nullable=True)
    _engine_number = db.Column('engine_number', db.String(200), nullable=True)
    is_ev = db.Column(db.Boolean, default=False)
    is_disabled = db.Column(db.Boolean, default=False)
    etc_card_id = db.Column(db.String(100), nullable=True)
    is_bound = db.Column(db.Boolean, default=False)
    _recognition_confidence = db.Column('recognition_confidence', db.Text, nullable=True)
    status = db.Column(db.String(20), default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    orders = db.relationship('ParkingOrder', backref='vehicle', lazy=True)

    @property
    def vehicle_vin(self):
        if self._vehicle_vin:
            try:
                return decrypt_data(self._vehicle_vin)
            except:
                return None
        return None

    @vehicle_vin.setter
    def vehicle_vin(self, value):
        if value:
            self._vehicle_vin = encrypt_data(value)
        else:
            self._vehicle_vin = None

    @property
    def engine_number(self):
        if self._engine_number:
            try:
                return decrypt_data(self._engine_number)
            except:
                return None
        return None

    @engine_number.setter
    def engine_number(self, value):
        if value:
            self._engine_number = encrypt_data(value)
        else:
            self._engine_number = None

    @property
    def recognition_confidence(self):
        if self._recognition_confidence:
            try:
                return json.loads(self._recognition_confidence)
            except:
                return None
        return None

    @recognition_confidence.setter
    def recognition_confidence(self, value):
        if value:
            self._recognition_confidence = json.dumps(value)
        else:
            self._recognition_confidence = None

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'user_id': self.user_id,
            'plate_number': mask_plate(self.plate_number),
            'plate_province': self.plate_province,
            'plate_city': self.plate_city,
            'vehicle_type': self.vehicle_type,
            'brand': self.brand,
            'model': self.model,
            'color': self.color,
            'is_ev': self.is_ev,
            'is_disabled': self.is_disabled,
            'is_bound': self.is_bound,
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }


class ParkingOrder(db.Model):
    __tablename__ = 'parking_orders'

    id = db.Column(db.String(50), primary_key=True)
    order_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    plate_number = db.Column(db.String(20), nullable=False, index=True)
    vehicle_id = db.Column(db.String(50), db.ForeignKey('vehicles.id'), nullable=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    lot_id = db.Column(db.String(50), db.ForeignKey('parking_lots.id'), nullable=False)
    zone_id = db.Column(db.String(50), db.ForeignKey('parking_zones.id'), nullable=True)
    space_id = db.Column(db.String(50), db.ForeignKey('parking_spaces.id'), nullable=True)
    
    entry_time = db.Column(db.DateTime, nullable=False, index=True)
    exit_time = db.Column(db.DateTime, nullable=True, index=True)
    duration_minutes = db.Column(db.Integer, default=0)
    
    entry_gate_id = db.Column(db.String(50), nullable=True)
    exit_gate_id = db.Column(db.String(50), nullable=True)
    entry_camera_id = db.Column(db.String(50), nullable=True)
    exit_camera_id = db.Column(db.String(50), nullable=True)
    
    _entry_image_path = db.Column('entry_image_path', db.String(500), nullable=True)
    _exit_image_path = db.Column('exit_image_path', db.String(500), nullable=True)
    entry_confidence = db.Column(db.Float, default=1.0)
    exit_confidence = db.Column(db.Float, default=1.0)
    
    vehicle_type = db.Column(db.String(20), default='car')
    status = db.Column(db.String(20), default='active')
    sub_status = db.Column(db.String(20), nullable=True)
    
    base_amount = db.Column(db.Numeric(10, 2), default=0)
    total_amount = db.Column(db.Numeric(10, 2), default=0)
    discount_amount = db.Column(db.Numeric(10, 2), default=0)
    final_amount = db.Column(db.Numeric(10, 2), default=0)
    paid_amount = db.Column(db.Numeric(10, 2), default=0)
    balance_due = db.Column(db.Numeric(10, 2), default=0)
    
    coupon_code = db.Column(db.String(50), nullable=True)
    member_level = db.Column(db.String(20), nullable=True)
    _pricing_details = db.Column('pricing_details', db.Text, nullable=True)
    _discount_details = db.Column('discount_details', db.Text, nullable=True)
    
    payment_status = db.Column(db.String(20), default='unpaid')
    payment_method = db.Column(db.String(20), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    
    _billing_params = db.Column('billing_params', db.Text, nullable=True)
    
    is_prepaid = db.Column(db.Boolean, default=False)
    prepaid_at = db.Column(db.DateTime, nullable=True)
    prepaid_valid_until = db.Column(db.DateTime, nullable=True)
    
    is_evasion = db.Column(db.Boolean, default=False)
    evasion_level = db.Column(db.Integer, default=0)
    _evasion_details = db.Column('evasion_details', db.Text, nullable=True)
    
    is_disputed = db.Column(db.Boolean, default=False)
    dispute_status = db.Column(db.String(20), nullable=True)
    dispute_reason = db.Column(db.Text, nullable=True)
    
    _metadata = db.Column('metadata', db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_order_plate_status', 'plate_number', 'status'),
        db.Index('idx_order_lot_status', 'lot_id', 'status'),
        db.Index('idx_order_entry_time', 'entry_time'),
        db.Index('idx_order_payment_status', 'payment_status'),
    )

    @property
    def pricing_details(self):
        if self._pricing_details:
            try:
                return json.loads(self._pricing_details)
            except:
                return None
        return None

    @pricing_details.setter
    def pricing_details(self, value):
        if value:
            self._pricing_details = json.dumps(value)
        else:
            self._pricing_details = None

    @property
    def discount_details(self):
        if self._discount_details:
            try:
                return json.loads(self._discount_details)
            except:
                return None
        return None

    @discount_details.setter
    def discount_details(self, value):
        if value:
            self._discount_details = json.dumps(value)
        else:
            self._discount_details = None

    @property
    def billing_params(self):
        if self._billing_params:
            try:
                return json.loads(self._billing_params)
            except:
                return None
        return None

    @billing_params.setter
    def billing_params(self, value):
        if value:
            self._billing_params = json.dumps(value)
        else:
            self._billing_params = None

    @property
    def evasion_details(self):
        if self._evasion_details:
            try:
                return json.loads(self._evasion_details)
            except:
                return None
        return None

    @evasion_details.setter
    def evasion_details(self, value):
        if value:
            self._evasion_details = json.dumps(value)
        else:
            self._evasion_details = None

    @property
    def metadata(self):
        if self._metadata:
            try:
                return json.loads(self._metadata)
            except:
                return None
        return None

    @metadata.setter
    def metadata(self, value):
        if value:
            self._metadata = json.dumps(value)
        else:
            self._metadata = None

    def calculate_duration(self):
        if self.exit_time and self.entry_time:
            delta = self.exit_time - self.entry_time
            self.duration_minutes = int(delta.total_seconds() / 60)
            return self.duration_minutes
        return 0

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'order_no': self.order_no,
            'plate_number': mask_plate(self.plate_number),
            'vehicle_id': self.vehicle_id,
            'user_id': self.user_id,
            'lot_id': self.lot_id,
            'zone_id': self.zone_id,
            'space_id': self.space_id,
            'entry_time': self.entry_time.isoformat() if self.entry_time else None,
            'exit_time': self.exit_time.isoformat() if self.exit_time else None,
            'duration_minutes': self.duration_minutes,
            'vehicle_type': self.vehicle_type,
            'status': self.status,
            'sub_status': self.sub_status,
            'base_amount': float(self.base_amount) if self.base_amount else 0,
            'total_amount': float(self.total_amount) if self.total_amount else 0,
            'discount_amount': float(self.discount_amount) if self.discount_amount else 0,
            'final_amount': float(self.final_amount) if self.final_amount else 0,
            'paid_amount': float(self.paid_amount) if self.paid_amount else 0,
            'balance_due': float(self.balance_due) if self.balance_due else 0,
            'coupon_code': self.coupon_code,
            'member_level': self.member_level,
            'payment_status': self.payment_status,
            'payment_method': self.payment_method,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'is_prepaid': self.is_prepaid,
            'prepaid_at': self.prepaid_at.isoformat() if self.prepaid_at else None,
            'is_evasion': self.is_evasion,
            'evasion_level': self.evasion_level,
            'is_disputed': self.is_disputed,
            'dispute_status': self.dispute_status,
            'pricing_details': self.pricing_details,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
