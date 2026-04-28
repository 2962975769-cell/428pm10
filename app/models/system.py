from datetime import datetime
from decimal import Decimal
from app.extensions import db
from app.utils.encryption import encrypt_data, decrypt_data
import json


class SystemLog(db.Model):
    __tablename__ = 'system_logs'

    id = db.Column(db.String(50), primary_key=True)
    log_level = db.Column(db.String(20), default='info', index=True)
    log_type = db.Column(db.String(50), nullable=True, index=True)
    
    message = db.Column(db.Text, nullable=False)
    _details = db.Column('details', db.Text, nullable=True)
    
    module_name = db.Column(db.String(100), nullable=True)
    function_name = db.Column(db.String(100), nullable=True)
    
    user_id = db.Column(db.String(50), nullable=True, index=True)
    username = db.Column(db.String(100), nullable=True)
    ip_address = db.Column(db.String(50), nullable=True)
    user_agent = db.Column(db.String(500), nullable=True)
    
    request_path = db.Column(db.String(200), nullable=True)
    request_method = db.Column(db.String(10), nullable=True)
    request_id = db.Column(db.String(50), nullable=True, index=True)
    
    plate_number = db.Column(db.String(20), nullable=True, index=True)
    order_id = db.Column(db.String(50), nullable=True, index=True)
    lot_id = db.Column(db.String(50), nullable=True)
    
    _sensitive_data = db.Column('sensitive_data', db.Text, nullable=True)
    
    exception_type = db.Column(db.String(200), nullable=True)
    exception_message = db.Column(db.Text, nullable=True)
    _stack_trace = db.Column('stack_trace', db.Text, nullable=True)
    
    duration_ms = db.Column(db.Integer, nullable=True)
    status_code = db.Column(db.Integer, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (
        db.Index('idx_system_log_level_time', 'log_level', 'created_at'),
        db.Index('idx_system_log_type_time', 'log_type', 'created_at'),
        db.Index('idx_system_log_user', 'user_id', 'created_at'),
        db.Index('idx_system_log_request', 'request_id'),
    )

    @property
    def details(self):
        if self._details:
            try:
                return json.loads(self._details)
            except:
                return {}
        return {}

    @details.setter
    def details(self, value):
        if value:
            self._details = json.dumps(value)
        else:
            self._details = None

    @property
    def sensitive_data(self):
        if self._sensitive_data:
            try:
                encrypted = json.loads(self._sensitive_data)
                return {k: decrypt_data(v) for k, v in encrypted.items()}
            except:
                return {}
        return {}

    @sensitive_data.setter
    def sensitive_data(self, value):
        if value:
            encrypted = {k: encrypt_data(str(v)) for k, v in value.items()}
            self._sensitive_data = json.dumps(encrypted)
        else:
            self._sensitive_data = None

    @property
    def stack_trace(self):
        if self._stack_trace:
            try:
                return decrypt_data(self._stack_trace)
            except:
                return None
        return None

    @stack_trace.setter
    def stack_trace(self, value):
        if value:
            self._stack_trace = encrypt_data(value)
        else:
            self._stack_trace = None

    def to_dict(self):
        from app.utils.encryption import mask_plate
        return {
            'id': self.id,
            'log_level': self.log_level,
            'log_type': self.log_type,
            'message': self.message,
            'details': self.details,
            'module_name': self.module_name,
            'function_name': self.function_name,
            'user_id': self.user_id,
            'username': self.username,
            'ip_address': self.ip_address,
            'user_agent': self.user_agent,
            'request_path': self.request_path,
            'request_method': self.request_method,
            'request_id': self.request_id,
            'plate_number': mask_plate(self.plate_number) if self.plate_number else None,
            'order_id': self.order_id,
            'lot_id': self.lot_id,
            'exception_type': self.exception_type,
            'exception_message': self.exception_message,
            'duration_ms': self.duration_ms,
            'status_code': self.status_code,
            'created_at': self.created_at.isoformat()
        }


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.String(50), primary_key=True)
    audit_type = db.Column(db.String(50), nullable=False, index=True)
    action = db.Column(db.String(100), nullable=False)
    
    resource_type = db.Column(db.String(50), nullable=True)
    resource_id = db.Column(db.String(50), nullable=True, index=True)
    resource_name = db.Column(db.String(200), nullable=True)
    
    user_id = db.Column(db.String(50), nullable=False, index=True)
    username = db.Column(db.String(100), nullable=True)
    user_role = db.Column(db.String(20), nullable=True)
    ip_address = db.Column(db.String(50), nullable=True)
    user_agent = db.Column(db.String(500), nullable=True)
    
    _old_values = db.Column('old_values', db.Text, nullable=True)
    _new_values = db.Column('new_values', db.Text, nullable=True)
    _sensitive_fields = db.Column('sensitive_fields', db.Text, nullable=True)
    
    description = db.Column(db.Text, nullable=True)
    
    request_path = db.Column(db.String(200), nullable=True)
    request_method = db.Column(db.String(10), nullable=True)
    request_id = db.Column(db.String(50), nullable=True)
    
    is_sensitive = db.Column(db.Boolean, default=False)
    risk_level = db.Column(db.String(20), default='low')
    
    related_audit_id = db.Column(db.String(50), nullable=True)
    
    status = db.Column(db.String(20), default='completed')
    error_message = db.Column(db.Text, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (
        db.Index('idx_audit_type_time', 'audit_type', 'created_at'),
        db.Index('idx_audit_user_time', 'user_id', 'created_at'),
        db.Index('idx_audit_resource', 'resource_type', 'resource_id'),
    )

    @property
    def old_values(self):
        if self._old_values:
            try:
                return json.loads(self._old_values)
            except:
                return {}
        return {}

    @old_values.setter
    def old_values(self, value):
        if value:
            self._old_values = json.dumps(value)
        else:
            self._old_values = None

    @property
    def new_values(self):
        if self._new_values:
            try:
                return json.loads(self._new_values)
            except:
                return {}
        return {}

    @new_values.setter
    def new_values(self, value):
        if value:
            self._new_values = json.dumps(value)
        else:
            self._new_values = None

    @property
    def sensitive_fields(self):
        if self._sensitive_fields:
            try:
                return json.loads(self._sensitive_fields)
            except:
                return []
        return []

    @sensitive_fields.setter
    def sensitive_fields(self, value):
        if value:
            self._sensitive_fields = json.dumps(value)
        else:
            self._sensitive_fields = None

    def to_dict(self):
        return {
            'id': self.id,
            'audit_type': self.audit_type,
            'action': self.action,
            'resource_type': self.resource_type,
            'resource_id': self.resource_id,
            'resource_name': self.resource_name,
            'user_id': self.user_id,
            'username': self.username,
            'user_role': self.user_role,
            'ip_address': self.ip_address,
            'user_agent': self.user_agent,
            'old_values': self.old_values,
            'new_values': self.new_values,
            'sensitive_fields': self.sensitive_fields,
            'description': self.description,
            'request_path': self.request_path,
            'request_method': self.request_method,
            'request_id': self.request_id,
            'is_sensitive': self.is_sensitive,
            'risk_level': self.risk_level,
            'related_audit_id': self.related_audit_id,
            'status': self.status,
            'error_message': self.error_message,
            'created_at': self.created_at.isoformat()
        }


class DisasterRecovery(db.Model):
    __tablename__ = 'disaster_recovery'

    id = db.Column(db.String(50), primary_key=True)
    backup_id = db.Column(db.String(50), unique=True, nullable=False, index=True)
    backup_type = db.Column(db.String(20), default='full')
    
    backup_name = db.Column(db.String(200), nullable=True)
    description = db.Column(db.Text, nullable=True)
    
    lot_id = db.Column(db.String(50), nullable=True)
    lot_name = db.Column(db.String(200), nullable=True)
    
    _backup_config = db.Column('backup_config', db.Text, nullable=True)
    _backup_paths = db.Column('backup_paths', db.Text, nullable=True)
    
    database_size = db.Column(db.BigInteger, default=0)
    files_size = db.Column(db.BigInteger, default=0)
    total_size = db.Column(db.BigInteger, default=0)
    
    tables_included = db.Column(db.Integer, default=0)
    tables_excluded = db.Column(db.Integer, default=0)
    files_included = db.Column(db.Integer, default=0)
    
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Integer, default=0)
    
    created_by = db.Column(db.String(50), nullable=True)
    created_by_name = db.Column(db.String(100), nullable=True)
    
    is_encrypted = db.Column(db.Boolean, default=True)
    encryption_key_id = db.Column(db.String(50), nullable=True)
    
    is_verified = db.Column(db.Boolean, default=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    verified_by = db.Column(db.String(50), nullable=True)
    verification_result = db.Column(db.String(20), nullable=True)
    verification_notes = db.Column(db.Text, nullable=True)
    
    _restore_history = db.Column('restore_history', db.Text, nullable=True)
    
    storage_location = db.Column(db.String(200), nullable=True)
    storage_provider = db.Column(db.String(50), default='local')
    
    retention_days = db.Column(db.Integer, default=30)
    expire_at = db.Column(db.DateTime, nullable=True)
    
    is_archived = db.Column(db.Boolean, default=False)
    archived_at = db.Column(db.DateTime, nullable=True)
    
    status = db.Column(db.String(20), default='pending')
    sub_status = db.Column(db.String(20), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    
    _metadata = db.Column('metadata', db.Text, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('idx_backup_type_time', 'backup_type', 'created_at'),
        db.Index('idx_backup_status', 'status'),
        db.Index('idx_backup_expire', 'expire_at'),
    )

    @property
    def backup_config(self):
        if self._backup_config:
            try:
                return json.loads(self._backup_config)
            except:
                return {}
        return {}

    @backup_config.setter
    def backup_config(self, value):
        if value:
            self._backup_config = json.dumps(value)
        else:
            self._backup_config = None

    @property
    def backup_paths(self):
        if self._backup_paths:
            try:
                return json.loads(self._backup_paths)
            except:
                return []
        return []

    @backup_paths.setter
    def backup_paths(self, value):
        if value:
            self._backup_paths = json.dumps(value)
        else:
            self._backup_paths = None

    @property
    def restore_history(self):
        if self._restore_history:
            try:
                return json.loads(self._restore_history)
            except:
                return []
        return []

    @restore_history.setter
    def restore_history(self, value):
        if value:
            self._restore_history = json.dumps(value)
        else:
            self._restore_history = None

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

    def add_restore_record(self, restore_id, restored_by, restored_at, result, notes=None):
        history = self.restore_history
        history.append({
            'restore_id': restore_id,
            'restored_by': restored_by,
            'restored_at': restored_at.isoformat() if restored_at else None,
            'result': result,
            'notes': notes
        })
        self.restore_history = history

    def to_dict(self):
        return {
            'id': self.id,
            'backup_id': self.backup_id,
            'backup_type': self.backup_type,
            'backup_name': self.backup_name,
            'description': self.description,
            'lot_id': self.lot_id,
            'lot_name': self.lot_name,
            'backup_config': self.backup_config,
            'backup_paths': self.backup_paths,
            'database_size': self.database_size,
            'files_size': self.files_size,
            'total_size': self.total_size,
            'tables_included': self.tables_included,
            'tables_excluded': self.tables_excluded,
            'files_included': self.files_included,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'duration_seconds': self.duration_seconds,
            'created_by': self.created_by,
            'created_by_name': self.created_by_name,
            'is_encrypted': self.is_encrypted,
            'encryption_key_id': self.encryption_key_id,
            'is_verified': self.is_verified,
            'verified_at': self.verified_at.isoformat() if self.verified_at else None,
            'verified_by': self.verified_by,
            'verification_result': self.verification_result,
            'verification_notes': self.verification_notes,
            'restore_history': self.restore_history,
            'storage_location': self.storage_location,
            'storage_provider': self.storage_provider,
            'retention_days': self.retention_days,
            'expire_at': self.expire_at.isoformat() if self.expire_at else None,
            'is_archived': self.is_archived,
            'archived_at': self.archived_at.isoformat() if self.archived_at else None,
            'status': self.status,
            'sub_status': self.sub_status,
            'error_message': self.error_message,
            'metadata': self.metadata,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
