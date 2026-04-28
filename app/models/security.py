from datetime import datetime
from app.extensions import db

class PricingRule(db.Model):
    __tablename__ = 'pricing_rules'

    id = db.Column(db.String(50), primary_key=True)
    lot_id = db.Column(db.String(50), db.ForeignKey('parking_lots.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    rule_type = db.Column(db.String(20), nullable=False)
    priority = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    effective_date = db.Column(db.Date, nullable=True)
    expire_date = db.Column(db.Date, nullable=True)
    _conditions = db.Column('conditions', db.Text, nullable=True)
    _pricing_config = db.Column('pricing_config', db.Text, nullable=True)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    lot = db.relationship('ParkingLot', backref='pricing_rules', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'lot_id': self.lot_id,
            'name': self.name,
            'rule_type': self.rule_type,
            'priority': self.priority,
            'is_active': self.is_active,
            'effective_date': self.effective_date.isoformat() if self.effective_date else None,
            'expire_date': self.expire_date.isoformat() if self.expire_date else None,
            'description': self.description,
            'created_at': self.created_at.isoformat()
        }

class ZonePricing(db.Model):
    __tablename__ = 'zone_pricing'

    id = db.Column(db.String(50), primary_key=True)
    zone_id = db.Column(db.String(50), db.ForeignKey('parking_zones.id'), nullable=False)
    pricing_rule_id = db.Column(db.String(50), db.ForeignKey('pricing_rules.id'), nullable=True)
    base_rate = db.Column(db.Numeric(10, 2), nullable=False)
    base_duration = db.Column(db.Integer, default=60)
    incremental_rate = db.Column(db.Numeric(10, 2), nullable=False)
    incremental_duration = db.Column(db.Integer, default=30)
    max_daily_rate = db.Column(db.Numeric(10, 2), nullable=True)
    max_weekly_rate = db.Column(db.Numeric(10, 2), nullable=True)
    max_monthly_rate = db.Column(db.Numeric(10, 2), nullable=True)
    free_duration = db.Column(db.Integer, default=15)
    peak_multiplier = db.Column(db.Numeric(5, 2), default=1.0)
    off_peak_multiplier = db.Column(db.Numeric(5, 2), default=1.0)
    _time_slots = db.Column('time_slots', db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    effective_date = db.Column(db.Date, nullable=True)
    expire_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    zone = db.relationship('ParkingZone', backref='pricing', lazy=True)
    pricing_rule = db.relationship('PricingRule', backref='zone_pricings', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'zone_id': self.zone_id,
            'base_rate': float(self.base_rate),
            'base_duration': self.base_duration,
            'incremental_rate': float(self.incremental_rate),
            'incremental_duration': self.incremental_duration,
            'max_daily_rate': float(self.max_daily_rate) if self.max_daily_rate else None,
            'max_weekly_rate': float(self.max_weekly_rate) if self.max_weekly_rate else None,
            'max_monthly_rate': float(self.max_monthly_rate) if self.max_monthly_rate else None,
            'free_duration': self.free_duration,
            'peak_multiplier': float(self.peak_multiplier),
            'off_peak_multiplier': float(self.off_peak_multiplier),
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat()
        }
