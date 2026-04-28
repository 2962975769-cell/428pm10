from datetime import datetime
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data

class PaymentTransaction(db.Model):
    __tablename__ = 'payment_transactions'

    id = db.Column(db.String(50), primary_key=True)
    order_id = db.Column(db.String(50), db.ForeignKey('parking_orders.id'), nullable=False)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    payment_method = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    discount_amount = db.Column(db.Numeric(10, 2), default=0)
    final_amount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(20), default='pending')
    transaction_no = db.Column(db.String(100), unique=True, nullable=True)
    third_party_no = db.Column(db.String(100), nullable=True)
    _payment_info = db.Column('payment_info', db.Text, nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    expired_at = db.Column(db.DateTime, nullable=True)
    refund_amount = db.Column(db.Numeric(10, 2), default=0)
    refund_status = db.Column(db.String(20), default='none')
    refunded_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    order = db.relationship('ParkingOrder', backref='payments', lazy=True)
    user = db.relationship('User', backref='payments', lazy=True)

    @property
    def payment_info(self):
        if self._payment_info:
            return decrypt_data(self._payment_info)
        return None

    @payment_info.setter
    def payment_info(self, value):
        if value:
            self._payment_info = encrypt_data(value)
        else:
            self._payment_info = None

    def to_dict(self):
        return {
            'id': self.id,
            'order_id': self.order_id,
            'user_id': self.user_id,
            'payment_method': self.payment_method,
            'amount': float(self.amount),
            'discount_amount': float(self.discount_amount),
            'final_amount': float(self.final_amount),
            'status': self.status,
            'transaction_no': self.transaction_no,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'expired_at': self.expired_at.isoformat() if self.expired_at else None,
            'refund_amount': float(self.refund_amount),
            'refund_status': self.refund_status,
            'created_at': self.created_at.isoformat()
        }

class Invoice(db.Model):
    __tablename__ = 'invoices'

    id = db.Column(db.String(50), primary_key=True)
    transaction_id = db.Column(db.String(50), db.ForeignKey('payment_transactions.id'), nullable=False)
    order_id = db.Column(db.String(50), db.ForeignKey('parking_orders.id'), nullable=False)
    user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True)
    invoice_no = db.Column(db.String(50), unique=True, nullable=False)
    invoice_type = db.Column(db.String(20), default='electronic')
    title = db.Column(db.String(200), nullable=False)
    tax_id = db.Column(db.String(50), nullable=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    tax_amount = db.Column(db.Numeric(10, 2), default=0)
    _content = db.Column('content', db.Text, nullable=True)
    status = db.Column(db.String(20), default='pending')
    issued_at = db.Column(db.DateTime, nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    email = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    transaction = db.relationship('PaymentTransaction', backref='invoices', lazy=True)
    order = db.relationship('ParkingOrder', backref='invoices', lazy=True)
    user = db.relationship('User', backref='invoices', lazy=True)

    @property
    def content(self):
        if self._content:
            return decrypt_data(self._content)
        return None

    @content.setter
    def content(self, value):
        if value:
            self._content = encrypt_data(value)
        else:
            self._content = None

    def to_dict(self):
        return {
            'id': self.id,
            'transaction_id': self.transaction_id,
            'invoice_no': self.invoice_no,
            'invoice_type': self.invoice_type,
            'title': self.title,
            'tax_id': self.tax_id,
            'amount': float(self.amount),
            'tax_amount': float(self.tax_amount),
            'status': self.status,
            'issued_at': self.issued_at.isoformat() if self.issued_at else None,
            'email': self.email,
            'created_at': self.created_at.isoformat()
        }
