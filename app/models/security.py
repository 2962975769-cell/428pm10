from datetime import datetime
from decimal import Decimal
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data
import json


class AbnormalBehavior(db.Model):
    __tablename__ = 'abnormal_behaviors'

    id = db.Column(db.String(50), primary_key=True)
    behavior_type = db.Column(db.String(50), nullable=False, index=True)
    
    plate_number = db.Column(db.String(20), nullable=True, index=True)
    vehicle_id = db.Column(db.String(50), db.ForeignKey('vehicles.id'), nullable=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    order_id = db.Column(db.String(50), nullable=True, index=True)
    
    lot_id = db.Column(db.String(50), nullable=True, index=True)
    zone_id = db.Column(db.String(50), nullable=True)
    gate_id = db.Column(db.String(50), nullable=True)
    camera_id = db.Column(db.String(50), nullable=True)
    
    detected_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    location = db.Column(db.String(200), nullable=True)
    
    severity = db.Column(db.String(20), default='low')
    confidence_score = db.Column(db.Float, default=1.0)
    
    _evidence_data = db.Column('evidence_data', db.Text, nullable=True)
    _image_paths = db.Column('image_paths', db.Text, nullable=True)
    _metadata = db.Column('metadata', db.Text, nullable=True)
    
    description = db.Column(db.Text, nullable=True)
    suggested_action = db.Column(db.String(100), nullable=True)
    
    is_handled = db.Column(db.Boolean, default=False)
    handled_by = db.Column(db.String(50), nullable=True)
    handled_at = db.Column(db.DateTime, nullable=True)
    handling_result = db.Column(db.String(200), nullable=True)
    handling_notes = db.Column(db.Text, nullable=True)
    
    alert_sent = db.Column(db.Boolean, default=False)
    alert_sent_at = db.Column(db.DateTime, nullable=True)
    
    related_blacklist_id = db.Column(db.String(50), nullable=True)
    related_recovery_id = db.Column(db.String(50), nullable=True)
    
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_abnormal_type_time', 'behavior_type', 'detected_at'),
        db.Index('idx_abnormal_plate', 'plate_number'),
    )

    @property
    def evidence_data(self):
        if self._evidence_data:
            try:
                return json.loads(self._evidence_data)
            except:
                return {}
        return {}

    @evidence_data.setter
    def evidence_data(self, value):
        if value:
            self._evidence_data = json.dumps(value)
        else:
            self._evidence_data = None

    @property
    def image_paths(self):
        if self._image_paths:
            try:
                return json.loads(self._image_paths)
            except:
                return []
        return []

    @image_paths.setter
    def image_paths(self, value):
        if value:
            self._image_paths = json.dumps(value)
        else:
            self._image_paths = None

    @property
    def metadata(self):
        if self._metadata:
            try:
                return json.loads(self._metadata)
            except:
                return {}
        return {}

    @metadata.setter
    def metadata(self, value):
        if value:
            self._metadata = json.dumps(value)
        else:
            self._metadata = None

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'behavior_type': self.behavior_type,
            'plate_number': mask_plate(self.plate_number) if self.plate_number else None,
            'vehicle_id': self.vehicle_id,
            'user_id': self.user_id,
            'order_id': self.order_id,
            'lot_id': self.lot_id,
            'zone_id': self.zone_id,
            'gate_id': self.gate_id,
            'camera_id': self.camera_id,
            'detected_at': self.detected_at.isoformat() if self.detected_at else None,
            'location': self.location,
            'severity': self.severity,
            'confidence_score': self.confidence_score,
            'evidence_data': self.evidence_data,
            'image_paths': self.image_paths,
            'description': self.description,
            'suggested_action': self.suggested_action,
            'is_handled': self.is_handled,
            'handled_by': self.handled_by,
            'handled_at': self.handled_at.isoformat() if self.handled_at else None,
            'handling_result': self.handling_result,
            'alert_sent': self.alert_sent,
            'alert_sent_at': self.alert_sent_at.isoformat() if self.alert_sent_at else None,
            'related_blacklist_id': self.related_blacklist_id,
            'related_recovery_id': self.related_recovery_id,
            'status': self.status,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class RecoveryRecord(db.Model):
    __tablename__ = 'recovery_records'

    id = db.Column(db.String(50), primary_key=True)
    recovery_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    
    plate_number = db.Column(db.String(20), nullable=False, index=True)
    vehicle_id = db.Column(db.String(50), db.ForeignKey('vehicles.id'), nullable=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    
    related_order_id = db.Column(db.String(50), nullable=True)
    related_blacklist_id = db.Column(db.String(50), nullable=True)
    
    recovery_level = db.Column(db.Integer, default=1)
    recovery_type = db.Column(db.String(20), default='escaped')
    
    unpaid_amount = db.Column(db.Numeric(10, 2), default=0)
    late_fee = db.Column(db.Numeric(10, 2), default=0)
    total_amount = db.Column(db.Numeric(10, 2), default=0)
    discount_amount = db.Column(db.Numeric(10, 2), default=0)
    final_amount = db.Column(db.Numeric(10, 2), default=0)
    
    _recovery_details = db.Column('recovery_details', db.Text, nullable=True)
    _contact_attempts = db.Column('contact_attempts', db.Text, nullable=True)
    _metadata = db.Column('metadata', db.Text, nullable=True)
    
    first_attempt_at = db.Column(db.DateTime, nullable=True)
    last_attempt_at = db.Column(db.DateTime, nullable=True)
    attempt_count = db.Column(db.Integer, default=0)
    
    escalation_level = db.Column(db.Integer, default=0)
    escalated_at = db.Column(db.DateTime, nullable=True)
    escalated_to = db.Column(db.String(100), nullable=True)
    
    is_resolved = db.Column(db.Boolean, default=False)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolution_type = db.Column(db.String(20), nullable=True)
    resolution_detail = db.Column(db.Text, nullable=True)
    resolved_by = db.Column(db.String(50), nullable=True)
    
    payment_id = db.Column(db.String(50), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    
    status = db.Column(db.String(20), default='pending')
    sub_status = db.Column(db.String(20), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_recovery_plate', 'plate_number'),
        db.Index('idx_recovery_status', 'status'),
        db.Index('idx_recovery_resolved', 'is_resolved', 'created_at'),
    )

    @property
    def recovery_details(self):
        if self._recovery_details:
            try:
                return json.loads(self._recovery_details)
            except:
                return {}
        return {}

    @recovery_details.setter
    def recovery_details(self, value):
        if value:
            self._recovery_details = json.dumps(value)
        else:
            self._recovery_details = None

    @property
    def contact_attempts(self):
        if self._contact_attempts:
            try:
                return json.loads(self._contact_attempts)
            except:
                return []
        return []

    @contact_attempts.setter
    def contact_attempts(self, value):
        if value:
            self._contact_attempts = json.dumps(value)
        else:
            self._contact_attempts = None

    @property
    def metadata(self):
        if self._metadata:
            try:
                return json.loads(self._metadata)
            except:
                return {}
        return {}

    @metadata.setter
    def metadata(self, value):
        if value:
            self._metadata = json.dumps(value)
        else:
            self._metadata = None

    def add_contact_attempt(self, attempt_type, result, notes=None, operator=None):
        attempts = self.contact_attempts
        attempts.append({
            'type': attempt_type,
            'result': result,
            'notes': notes,
            'operator': operator,
            'timestamp': datetime.utcnow().isoformat()
        })
        self.contact_attempts = attempts
        self.attempt_count += 1
        self.last_attempt_at = datetime.utcnow()
        if not self.first_attempt_at:
            self.first_attempt_at = datetime.utcnow()

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'recovery_no': self.recovery_no,
            'plate_number': mask_plate(self.plate_number) if self.plate_number else None,
            'vehicle_id': self.vehicle_id,
            'user_id': self.user_id,
            'related_order_id': self.related_order_id,
            'related_blacklist_id': self.related_blacklist_id,
            'recovery_level': self.recovery_level,
            'recovery_type': self.recovery_type,
            'unpaid_amount': float(self.unpaid_amount) if self.unpaid_amount else 0,
            'late_fee': float(self.late_fee) if self.late_fee else 0,
            'total_amount': float(self.total_amount) if self.total_amount else 0,
            'discount_amount': float(self.discount_amount) if self.discount_amount else 0,
            'final_amount': float(self.final_amount) if self.final_amount else 0,
            'recovery_details': self.recovery_details,
            'contact_attempts': self.contact_attempts,
            'first_attempt_at': self.first_attempt_at.isoformat() if self.first_attempt_at else None,
            'last_attempt_at': self.last_attempt_at.isoformat() if self.last_attempt_at else None,
            'attempt_count': self.attempt_count,
            'escalation_level': self.escalation_level,
            'escalated_at': self.escalated_at.isoformat() if self.escalated_at else None,
            'escalated_to': self.escalated_to,
            'is_resolved': self.is_resolved,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'resolution_type': self.resolution_type,
            'resolution_detail': self.resolution_detail,
            'resolved_by': self.resolved_by,
            'payment_id': self.payment_id,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'status': self.status,
            'sub_status': self.sub_status,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class Reconciliation(db.Model):
    __tablename__ = 'reconciliations'

    id = db.Column(db.String(50), primary_key=True)
    reconciliation_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    
    reconciliation_date = db.Column(db.Date, nullable=False, index=True)
    reconciliation_type = db.Column(db.String(20), default='daily')
    
    lot_id = db.Column(db.String(50), nullable=True, index=True)
    lot_name = db.Column(db.String(200), nullable=True)
    
    total_orders = db.Column(db.Integer, default=0)
    total_amount = db.Column(db.Numeric(10, 2), default=0)
    
    system_amount = db.Column(db.Numeric(10, 2), default=0)
    payment_gateway_amount = db.Column(db.Numeric(10, 2), default=0)
    bank_amount = db.Column(db.Numeric(10, 2), default=0)
    
    discrepancy_amount = db.Column(db.Numeric(10, 2), default=0)
    discrepancy_count = db.Column(db.Integer, default=0)
    discrepancy_percentage = db.Column(db.Float, default=0)
    
    _discrepancy_details = db.Column('discrepancy_details', db.Text, nullable=True)
    _payment_breakdown = db.Column('payment_breakdown', db.Text, nullable=True)
    _metadata = db.Column('metadata', db.Text, nullable=True)
    
    is_alerted = db.Column(db.Boolean, default=False)
    alert_level = db.Column(db.String(20), nullable=True)
    alerted_at = db.Column(db.DateTime, nullable=True)
    
    is_investigated = db.Column(db.Boolean, default=False)
    investigated_by = db.Column(db.String(50), nullable=True)
    investigated_at = db.Column(db.DateTime, nullable=True)
    investigation_notes = db.Column(db.Text, nullable=True)
    
    is_resolved = db.Column(db.Boolean, default=False)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolved_by = db.Column(db.String(50), nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    
    adjustment_amount = db.Column(db.Numeric(10, 2), default=0)
    adjustment_reason = db.Column(db.String(200), nullable=True)
    
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_recon_date', 'reconciliation_date'),
        db.Index('idx_recon_lot_date', 'lot_id', 'reconciliation_date'),
        db.Index('idx_recon_status', 'status'),
    )

    @property
    def discrepancy_details(self):
        if self._discrepancy_details:
            try:
                return json.loads(self._discrepancy_details)
            except:
                return []
        return []

    @discrepancy_details.setter
    def discrepancy_details(self, value):
        if value:
            self._discrepancy_details = json.dumps(value)
        else:
            self._discrepancy_details = None

    @property
    def payment_breakdown(self):
        if self._payment_breakdown:
            try:
                return json.loads(self._payment_breakdown)
            except:
                return {}
        return {}

    @payment_breakdown.setter
    def payment_breakdown(self, value):
        if value:
            self._payment_breakdown = json.dumps(value)
        else:
            self._payment_breakdown = None

    @property
    def metadata(self):
        if self._metadata:
            try:
                return json.loads(self._metadata)
            except:
                return {}
        return {}

    @metadata.setter
    def metadata(self, value):
        if value:
            self._metadata = json.dumps(value)
        else:
            self._metadata = None

    def to_dict(self):
        return {
            'id': self.id,
            'reconciliation_no': self.reconciliation_no,
            'reconciliation_date': self.reconciliation_date.isoformat() if self.reconciliation_date else None,
            'reconciliation_type': self.reconciliation_type,
            'lot_id': self.lot_id,
            'lot_name': self.lot_name,
            'total_orders': self.total_orders,
            'total_amount': float(self.total_amount) if self.total_amount else 0,
            'system_amount': float(self.system_amount) if self.system_amount else 0,
            'payment_gateway_amount': float(self.payment_gateway_amount) if self.payment_gateway_amount else 0,
            'bank_amount': float(self.bank_amount) if self.bank_amount else 0,
            'discrepancy_amount': float(self.discrepancy_amount) if self.discrepancy_amount else 0,
            'discrepancy_count': self.discrepancy_count,
            'discrepancy_percentage': self.discrepancy_percentage,
            'discrepancy_details': self.discrepancy_details,
            'payment_breakdown': self.payment_breakdown,
            'is_alerted': self.is_alerted,
            'alert_level': self.alert_level,
            'alerted_at': self.alerted_at.isoformat() if self.alerted_at else None,
            'is_investigated': self.is_investigated,
            'investigated_by': self.investigated_by,
            'investigated_at': self.investigated_at.isoformat() if self.investigated_at else None,
            'investigation_notes': self.investigation_notes,
            'is_resolved': self.is_resolved,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'resolved_by': self.resolved_by,
            'resolution_notes': self.resolution_notes,
            'adjustment_amount': float(self.adjustment_amount) if self.adjustment_amount else 0,
            'adjustment_reason': self.adjustment_reason,
            'status': self.status,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
