from datetime import datetime
from decimal import Decimal
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data, hash_password, verify_password
import json


class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.String(50), primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=True, index=True)
    _phone = db.Column('phone', db.String(200), unique=True, nullable=True, index=True)
    _email = db.Column('email', db.String(200), unique=True, nullable=True, index=True)
    _password_hash = db.Column('password_hash', db.String(256), nullable=True)
    
    real_name = db.Column(db.String(100), nullable=True)
    _id_card = db.Column('id_card', db.String(200), nullable=True)
    avatar_url = db.Column(db.String(500), nullable=True)
    
    is_verified = db.Column(db.Boolean, default=False)
    phone_verified = db.Column(db.Boolean, default=False)
    email_verified = db.Column(db.Boolean, default=False)
    real_name_verified = db.Column(db.Boolean, default=False)
    
    balance = db.Column(db.Numeric(10, 2), default=0)
    points = db.Column(db.Integer, default=0)
    recharge_amount = db.Column(db.Numeric(10, 2), default=0)
    
    is_active = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    is_staff = db.Column(db.Boolean, default=False)
    
    last_login_at = db.Column(db.DateTime, nullable=True)
    last_login_ip = db.Column(db.String(50), nullable=True)
    login_count = db.Column(db.Integer, default=0)
    
    _preferences = db.Column('preferences', db.Text, nullable=True)
    _metadata = db.Column('metadata', db.Text, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_user_phone', '_phone'),
        db.Index('idx_user_email', '_email'),
    )

    @property
    def phone(self):
        if self._phone:
            try:
                return decrypt_data(self._phone)
            except:
                return None
        return None

    @phone.setter
    def phone(self, value):
        if value:
            self._phone = encrypt_data(value)
        else:
            self._phone = None

    @property
    def email(self):
        if self._email:
            try:
                return decrypt_data(self._email)
            except:
                return None
        return None

    @email.setter
    def email(self, value):
        if value:
            self._email = encrypt_data(value)
        else:
            self._email = None

    @property
    def id_card(self):
        if self._id_card:
            try:
                return decrypt_data(self._id_card)
            except:
                return None
        return None

    @id_card.setter
    def id_card(self, value):
        if value:
            self._id_card = encrypt_data(value)
        else:
            self._id_card = None

    @property
    def password(self):
        raise AttributeError('password is not a readable attribute')

    @password.setter
    def password(self, password):
        self._password_hash = hash_password(password)

    def check_password(self, password):
        if not self._password_hash:
            return False
        return verify_password(password, self._password_hash)

    @property
    def preferences(self):
        if self._preferences:
            try:
                return json.loads(self._preferences)
            except:
                return {}
        return {}

    @preferences.setter
    def preferences(self, value):
        if value:
            self._preferences = json.dumps(value)
        else:
            self._preferences = None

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

    def has_role(self, role):
        if role == 'admin':
            return self.is_admin
        if role == 'staff':
            return self.is_staff
        return False

    def to_dict(self, include_sensitive=False):
        from app.utils.encryption import mask_phone, mask_email
        
        result = {
            'id': self.id,
            'username': self.username,
            'phone': mask_phone(self.phone) if self.phone else None,
            'email': mask_email(self.email) if self.email else None,
            'real_name': self.real_name,
            'avatar_url': self.avatar_url,
            'is_verified': self.is_verified,
            'phone_verified': self.phone_verified,
            'email_verified': self.email_verified,
            'real_name_verified': self.real_name_verified,
            'balance': float(self.balance) if self.balance else 0,
            'points': self.points,
            'is_active': self.is_active,
            'is_admin': self.is_admin,
            'is_staff': self.is_staff,
            'last_login_at': self.last_login_at.isoformat() if self.last_login_at else None,
            'login_count': self.login_count,
            'preferences': self.preferences,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
        
        if include_sensitive:
            result['real_name_original'] = self.real_name
        
        return result


class Member(db.Model):
    __tablename__ = 'members'

    id = db.Column(db.String(50), primary_key=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=False, unique=True, index=True)
    member_no = db.Column(db.String(50), unique=True, nullable=False, index=True)
    member_level = db.Column(db.String(20), default='bronze')
    
    balance = db.Column(db.Numeric(10, 2), default=0)
    points = db.Column(db.Integer, default=0)
    points_expire_at = db.Column(db.DateTime, nullable=True)
    
    _discount_config = db.Column('discount_config', db.Text, nullable=True)
    _benefits = db.Column('benefits', db.Text, nullable=True)
    
    join_date = db.Column(db.Date, nullable=True)
    expire_date = db.Column(db.Date, nullable=True)
    
    is_auto_renew = db.Column(db.Boolean, default=False)
    renewal_count = db.Column(db.Integer, default=0)
    
    total_parking_hours = db.Column(db.Float, default=0)
    total_spent_amount = db.Column(db.Numeric(10, 2), default=0)
    parking_count = db.Column(db.Integer, default=0)
    
    status = db.Column(db.String(20), default='active')
    _metadata = db.Column('metadata', db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref='member_info', lazy=True, uselist=False)

    @property
    def discount_config(self):
        if self._discount_config:
            try:
                return json.loads(self._discount_config)
            except:
                return {}
        return {}

    @discount_config.setter
    def discount_config(self, value):
        if value:
            self._discount_config = json.dumps(value)
        else:
            self._discount_config = None

    @property
    def benefits(self):
        if self._benefits:
            try:
                return json.loads(self._benefits)
            except:
                return []
        return []

    @benefits.setter
    def benefits(self, value):
        if value:
            self._benefits = json.dumps(value)
        else:
            self._benefits = None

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

    def is_active_member(self):
        if self.status != 'active':
            return False
        if self.expire_date:
            return self.expire_date >= datetime.utcnow().date()
        return True

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'member_no': self.member_no,
            'member_level': self.member_level,
            'balance': float(self.balance) if self.balance else 0,
            'points': self.points,
            'points_expire_at': self.points_expire_at.isoformat() if self.points_expire_at else None,
            'discount_config': self.discount_config,
            'benefits': self.benefits,
            'join_date': self.join_date.isoformat() if self.join_date else None,
            'expire_date': self.expire_date.isoformat() if self.expire_date else None,
            'is_auto_renew': self.is_auto_renew,
            'renewal_count': self.renewal_count,
            'total_parking_hours': self.total_parking_hours,
            'total_spent_amount': float(self.total_spent_amount) if self.total_spent_amount else 0,
            'parking_count': self.parking_count,
            'status': self.status,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class Blacklist(db.Model):
    __tablename__ = 'blacklists'

    id = db.Column(db.String(50), primary_key=True)
    plate_number = db.Column(db.String(20), nullable=False, index=True)
    vehicle_id = db.Column(db.String(50), db.ForeignKey('vehicles.id'), nullable=True)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    
    level = db.Column(db.Integer, default=1)
    reason = db.Column(db.Text, nullable=False)
    _evidence = db.Column('evidence', db.Text, nullable=True)
    
    related_order_id = db.Column(db.String(50), nullable=True)
    related_payment_id = db.Column(db.String(50), nullable=True)
    unpaid_amount = db.Column(db.Numeric(10, 2), default=0)
    
    reported_by = db.Column(db.String(50), nullable=True)
    reported_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    effective_date = db.Column(db.DateTime, default=datetime.utcnow)
    expire_date = db.Column(db.DateTime, nullable=True)
    
    is_permanent = db.Column(db.Boolean, default=False)
    is_appealable = db.Column(db.Boolean, default=True)
    
    appeal_status = db.Column(db.String(20), nullable=True)
    appeal_reason = db.Column(db.Text, nullable=True)
    appeal_decision = db.Column(db.Text, nullable=True)
    appealed_at = db.Column(db.DateTime, nullable=True)
    appeal_decided_at = db.Column(db.DateTime, nullable=True)
    
    resolution_type = db.Column(db.String(20), nullable=True)
    resolution_detail = db.Column(db.Text, nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)
    
    status = db.Column(db.String(20), default='active')
    _metadata = db.Column('metadata', db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_blacklist_plate_status', 'plate_number', 'status'),
        db.Index('idx_blacklist_user', 'user_id'),
    )

    @property
    def evidence(self):
        if self._evidence:
            try:
                return json.loads(self._evidence)
            except:
                return []
        return []

    @evidence.setter
    def evidence(self, value):
        if value:
            self._evidence = json.dumps(value)
        else:
            self._evidence = None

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

    def is_active_blacklist(self):
        if self.status != 'active':
            return False
        if self.is_permanent:
            return True
        if self.expire_date:
            return self.expire_date >= datetime.utcnow()
        return True

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'plate_number': mask_plate(self.plate_number),
            'vehicle_id': self.vehicle_id,
            'user_id': self.user_id,
            'level': self.level,
            'reason': self.reason,
            'evidence': self.evidence,
            'related_order_id': self.related_order_id,
            'unpaid_amount': float(self.unpaid_amount) if self.unpaid_amount else 0,
            'reported_by': self.reported_by,
            'reported_at': self.reported_at.isoformat() if self.reported_at else None,
            'effective_date': self.effective_date.isoformat() if self.effective_date else None,
            'expire_date': self.expire_date.isoformat() if self.expire_date else None,
            'is_permanent': self.is_permanent,
            'is_appealable': self.is_appealable,
            'appeal_status': self.appeal_status,
            'resolution_type': self.resolution_type,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'status': self.status,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
