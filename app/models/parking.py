from datetime import datetime
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data
import json


class ParkingLot(db.Model):
    __tablename__ = 'parking_lots'

    id = db.Column(db.String(50), primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    address = db.Column(db.String(500), nullable=True)
    total_spaces = db.Column(db.Integer, default=0)
    available_spaces = db.Column(db.Integer, default=0)
    disabled_spaces = db.Column(db.Integer, default=0)
    ev_spaces = db.Column(db.Integer, default=0)
    _operating_hours = db.Column('operating_hours', db.Text, nullable=True)
    _contact_info = db.Column('contact_info', db.Text, nullable=True)
    timezone = db.Column(db.String(50), default='Asia/Shanghai')
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(20), default='active')
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    zones = db.relationship('ParkingZone', backref='lot', lazy=True)
    spaces = db.relationship('ParkingSpace', backref='lot', lazy=True)

    @property
    def operating_hours(self):
        if self._operating_hours:
            try:
                return json.loads(self._operating_hours)
            except:
                return None
        return None

    @operating_hours.setter
    def operating_hours(self, value):
        if value:
            self._operating_hours = json.dumps(value)
        else:
            self._operating_hours = None

    @property
    def contact_info(self):
        if self._contact_info:
            try:
                return decrypt_data(self._contact_info)
            except:
                return None
        return None

    @contact_info.setter
    def contact_info(self, value):
        if value:
            self._contact_info = encrypt_data(value)
        else:
            self._contact_info = None

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'code': self.code,
            'address': self.address,
            'total_spaces': self.total_spaces,
            'available_spaces': self.available_spaces,
            'disabled_spaces': self.disabled_spaces,
            'ev_spaces': self.ev_spaces,
            'operating_hours': self.operating_hours,
            'status': self.status,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'created_at': self.created_at.isoformat()
        }


class ParkingZone(db.Model):
    __tablename__ = 'parking_zones'

    id = db.Column(db.String(50), primary_key=True)
    lot_id = db.Column(db.String(50), db.ForeignKey('parking_lots.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    zone_type = db.Column(db.String(20), default='general')
    total_spaces = db.Column(db.Integer, default=0)
    available_spaces = db.Column(db.Integer, default=0)
    floor = db.Column(db.Integer, default=1)
    section = db.Column(db.String(50), nullable=True)
    _pricing_config = db.Column('pricing_config', db.Text, nullable=True)
    entry_gate_id = db.Column(db.String(50), nullable=True)
    exit_gate_id = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    spaces = db.relationship('ParkingSpace', backref='zone', lazy=True)

    @property
    def pricing_config(self):
        if self._pricing_config:
            try:
                return json.loads(self._pricing_config)
            except:
                return None
        return None

    @pricing_config.setter
    def pricing_config(self, value):
        if value:
            self._pricing_config = json.dumps(value)
        else:
            self._pricing_config = None

    def to_dict(self):
        return {
            'id': self.id,
            'lot_id': self.lot_id,
            'name': self.name,
            'zone_type': self.zone_type,
            'total_spaces': self.total_spaces,
            'available_spaces': self.available_spaces,
            'floor': self.floor,
            'section': self.section,
            'pricing_config': self.pricing_config,
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }


class ParkingSpace(db.Model):
    __tablename__ = 'parking_spaces'

    id = db.Column(db.String(50), primary_key=True)
    lot_id = db.Column(db.String(50), db.ForeignKey('parking_lots.id'), nullable=False)
    zone_id = db.Column(db.String(50), db.ForeignKey('parking_zones.id'), nullable=True)
    space_number = db.Column(db.String(20), nullable=False)
    space_type = db.Column(db.String(20), default='regular')
    is_available = db.Column(db.Boolean, default=True)
    is_reserved = db.Column(db.Boolean, default=False)
    is_disabled = db.Column(db.Boolean, default=False)
    is_ev = db.Column(db.Boolean, default=False)
    current_vehicle_id = db.Column(db.String(50), nullable=True)
    current_order_id = db.Column(db.String(50), nullable=True)
    occupied_since = db.Column(db.DateTime, nullable=True)
    sensor_id = db.Column(db.String(50), nullable=True)
    camera_id = db.Column(db.String(50), nullable=True)
    _metadata = db.Column('metadata', db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('lot_id', 'space_number', name='uq_lot_space_number'),
    )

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

    def to_dict(self):
        return {
            'id': self.id,
            'lot_id': self.lot_id,
            'zone_id': self.zone_id,
            'space_number': self.space_number,
            'space_type': self.space_type,
            'is_available': self.is_available,
            'is_reserved': self.is_reserved,
            'is_disabled': self.is_disabled,
            'is_ev': self.is_ev,
            'current_vehicle_id': self.current_vehicle_id,
            'current_order_id': self.current_order_id,
            'occupied_since': self.occupied_since.isoformat() if self.occupied_since else None,
            'created_at': self.created_at.isoformat()
        }
