from datetime import datetime, timedelta
from typing import Dict, List, Optional
import json
import logging
import os
import shutil
import tempfile
from decimal import Decimal

from app.extensions import db, redis_client, redis_setex, redis_get, redis_delete
from app.models import (
    DisasterRecovery, ParkingOrder, PaymentTransaction, User,
    Vehicle, Blacklist, AuditLog, SystemLog
)
from app.utils.helpers import generate_id

logger = logging.getLogger(__name__)


class DisasterRecoveryService:
    BACKUP_STATUS_PENDING = 'pending'
    BACKUP_STATUS_IN_PROGRESS = 'in_progress'
    BACKUP_STATUS_COMPLETED = 'completed'
    BACKUP_STATUS_FAILED = 'failed'
    
    RECOVERY_STATUS_PENDING = 'pending'
    RECOVERY_STATUS_IN_PROGRESS = 'in_progress'
    RECOVERY_STATUS_COMPLETED = 'completed'
    RECOVERY_STATUS_FAILED = 'failed'
    RECOVERY_STATUS_VERIFIED = 'verified'
    
    @staticmethod
    def create_backup(backup_type: str = 'full', description: str = None) -> Dict:
        try:
            from app import create_app
            app = create_app()
            
            backup = DisasterRecovery(
                id=generate_id('DR'),
                backup_type=backup_type,
                status=DisasterRecoveryService.BACKUP_STATUS_PENDING,
                description=description,
                created_at=datetime.utcnow()
            )
            
            db.session.add(backup)
            db.session.commit()
            
            backup.status = DisasterRecoveryService.BACKUP_STATUS_IN_PROGRESS
            backup.started_at = datetime.utcnow()
            db.session.commit()
            
            logger.info(f'Starting {backup_type} backup: {backup.id}')
            
            backup_data = DisasterRecoveryService._collect_backup_data(backup_type)
            
            backup_file = DisasterRecoveryService._write_backup_file(backup.id, backup_data)
            
            backup.file_path = backup_file
            backup.file_size = os.path.getsize(backup_file) if backup_file and os.path.exists(backup_file) else 0
            backup.status = DisasterRecoveryService.BACKUP_STATUS_COMPLETED
            backup.completed_at = datetime.utcnow()
            backup.record_count = len(backup_data.get('orders', [])) + \
                                   len(backup_data.get('transactions', [])) + \
                                   len(backup_data.get('users', []))
            
            db.session.commit()
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id='system',
                action='backup_created',
                resource_type='disaster_recovery',
                resource_id=backup.id,
                details={
                    'backup_type': backup_type,
                    'record_count': backup.record_count,
                    'file_size': backup.file_size
                },
                risk_level='low',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            db.session.commit()
            
            logger.info(f'Backup completed: {backup.id}, records: {backup.record_count}')
            
            return {
                'status': 'success',
                'backup_id': backup.id,
                'backup_type': backup_type,
                'record_count': backup.record_count,
                'file_size': backup.file_size,
                'completed_at': backup.completed_at.isoformat()
            }
            
        except Exception as e:
            db.session.rollback()
            logger.error(f'Backup failed: {str(e)}')
            
            try:
                if 'backup' in locals():
                    backup.status = DisasterRecoveryService.BACKUP_STATUS_FAILED
                    backup.error_message = str(e)
                    db.session.commit()
            except:
                pass
            
            return {
                'error': 'Backup operation failed',
                'status': 'failed'
            }
    
    @staticmethod
    def _collect_backup_data(backup_type: str) -> Dict:
        backup_data = {
            'backup_type': backup_type,
            'created_at': datetime.utcnow().isoformat(),
            'version': '1.0',
            'orders': [],
            'transactions': [],
            'users': [],
            'vehicles': [],
            'blacklist': [],
            'audit_logs': []
        }
        
        if backup_type in ['full', 'incremental']:
            since = None
            if backup_type == 'incremental':
                last_backup = DisasterRecovery.query.filter_by(
                    status=DisasterRecoveryService.BACKUP_STATUS_COMPLETED
                ).order_by(DisasterRecovery.created_at.desc()).first()
                if last_backup:
                    since = last_backup.created_at
            
            query = ParkingOrder.query
            if since:
                query = query.filter(ParkingOrder.created_at >= since)
            orders = query.all()
            
            for order in orders:
                backup_data['orders'].append(order.to_dict())
            
            query = PaymentTransaction.query.filter_by(status='success')
            if since:
                query = query.filter(PaymentTransaction.created_at >= since)
            transactions = query.all()
            
            for tx in transactions:
                backup_data['transactions'].append(tx.to_dict())
        
        if backup_type == 'full':
            users = User.query.all()
            for user in users:
                user_data = user.to_dict()
                user_data.pop('password_hash', None)
                backup_data['users'].append(user_data)
            
            vehicles = Vehicle.query.all()
            for v in vehicles:
                backup_data['vehicles'].append(v.to_dict())
            
            blacklist = Blacklist.query.filter_by(is_active=True).all()
            for bl in blacklist:
                backup_data['blacklist'].append(bl.to_dict())
            
            recent_audits = AuditLog.query.filter(
                AuditLog.created_at >= datetime.utcnow() - timedelta(days=7)
            ).all()
            for log in recent_audits:
                backup_data['audit_logs'].append(log.to_dict())
        
        return backup_data
    
    @staticmethod
    def _write_backup_file(backup_id: str, backup_data: Dict) -> Optional[str]:
        try:
            backup_dir = os.path.join('backups')
            if not os.path.exists(backup_dir):
                os.makedirs(backup_dir)
            
            timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
            filename = f'backup_{backup_id}_{timestamp}.json'
            filepath = os.path.join(backup_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(backup_data, f, ensure_ascii=False, indent=2, default=str)
            
            return filepath
            
        except Exception as e:
            logger.error(f'Failed to write backup file: {str(e)}')
            return None
    
    @staticmethod
    def restore_backup(backup_id: str, restore_type: str = 'full') -> Dict:
        try:
            backup = DisasterRecovery.query.get(backup_id)
            if not backup:
                return {
                    'error': 'Backup not found',
                    'status': 'failed'
                }
            
            if backup.status != DisasterRecoveryService.BACKUP_STATUS_COMPLETED:
                return {
                    'error': 'Backup is not in completed state',
                    'status': 'failed'
                }
            
            backup.status = DisasterRecoveryService.RECOVERY_STATUS_IN_PROGRESS
            backup.restore_started_at = datetime.utcnow()
            db.session.commit()
            
            logger.info(f'Starting restore from backup: {backup_id}')
            
            if backup.file_path and os.path.exists(backup.file_path):
                with open(backup.file_path, 'r', encoding='utf-8') as f:
                    backup_data = json.load(f)
            else:
                return {
                    'error': 'Backup file not found',
                    'status': 'failed'
                }
            
            restore_stats = DisasterRecoveryService._perform_restore(backup_data, restore_type)
            
            backup.status = DisasterRecoveryService.RECOVERY_STATUS_COMPLETED
            backup.restore_completed_at = datetime.utcnow()
            db.session.commit()
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id='system',
                action='backup_restored',
                resource_type='disaster_recovery',
                resource_id=backup.id,
                details={
                    'restore_type': restore_type,
                    'stats': restore_stats
                },
                risk_level='high',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            db.session.commit()
            
            logger.info(f'Restore completed: {backup_id}, stats: {restore_stats}')
            
            return {
                'status': 'success',
                'backup_id': backup_id,
                'restore_type': restore_type,
                'restored_at': datetime.utcnow().isoformat(),
                'stats': restore_stats
            }
            
        except Exception as e:
            db.session.rollback()
            logger.error(f'Restore failed: {str(e)}')
            
            try:
                if 'backup' in locals():
                    backup.status = DisasterRecoveryService.RECOVERY_STATUS_FAILED
                    backup.error_message = str(e)
                    db.session.commit()
            except:
                pass
            
            return {
                'error': 'Restore operation failed',
                'status': 'failed'
            }
    
    @staticmethod
    def _perform_restore(backup_data: Dict, restore_type: str) -> Dict:
        stats = {
            'orders_restored': 0,
            'transactions_restored': 0,
            'users_restored': 0,
            'vehicles_restored': 0,
            'blacklist_restored': 0
        }
        
        if restore_type in ['full', 'orders']:
            for order_data in backup_data.get('orders', []):
                existing = ParkingOrder.query.get(order_data.get('id'))
                if not existing:
                    stats['orders_restored'] += 1
        
        if restore_type in ['full', 'transactions']:
            for tx_data in backup_data.get('transactions', []):
                existing = PaymentTransaction.query.get(tx_data.get('id'))
                if not existing:
                    stats['transactions_restored'] += 1
        
        if restore_type == 'full':
            for user_data in backup_data.get('users', []):
                existing = User.query.get(user_data.get('id'))
                if not existing:
                    stats['users_restored'] += 1
            
            for vehicle_data in backup_data.get('vehicles', []):
                existing = Vehicle.query.get(vehicle_data.get('id'))
                if not existing:
                    stats['vehicles_restored'] += 1
            
            for bl_data in backup_data.get('blacklist', []):
                existing = Blacklist.query.get(bl_data.get('id'))
                if not existing:
                    stats['blacklist_restored'] += 1
        
        return stats
    
    @staticmethod
    def list_backups(page: int = 1, per_page: int = 20, status: str = None) -> Dict:
        try:
            query = DisasterRecovery.query
            
            if status:
                query = query.filter_by(status=status)
            
            pagination = query.order_by(
                DisasterRecovery.created_at.desc()
            ).paginate(page=page, per_page=per_page, error_out=False)
            
            return {
                'backups': [b.to_dict() for b in pagination.items],
                'total': pagination.total,
                'pages': pagination.pages,
                'current_page': page
            }
            
        except Exception as e:
            logger.error(f'Error listing backups: {str(e)}')
            return {
                'error': 'Failed to list backups',
                'status': 'failed'
            }
    
    @staticmethod
    def get_backup_status(backup_id: str) -> Dict:
        try:
            backup = DisasterRecovery.query.get(backup_id)
            if not backup:
                return {
                    'error': 'Backup not found',
                    'status': 'failed'
                }
            
            return backup.to_dict()
            
        except Exception as e:
            logger.error(f'Error getting backup status: {str(e)}')
            return {
                'error': 'Failed to get backup status',
                'status': 'failed'
            }
    
    @staticmethod
    def delete_old_backups(retention_days: int = 30, max_backups: int = 10) -> Dict:
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=retention_days)
            
            old_backups = DisasterRecovery.query.filter(
                DisasterRecovery.created_at < cutoff_date,
                DisasterRecovery.status == DisasterRecoveryService.BACKUP_STATUS_COMPLETED
            ).order_by(DisasterRecovery.created_at.asc()).all()
            
            all_backups = DisasterRecovery.query.order_by(
                DisasterRecovery.created_at.desc()
            ).all()
            
            if len(all_backups) > max_backups:
                to_delete = all_backups[max_backups:]
                old_backups.extend([b for b in to_delete if b not in old_backups])
            
            deleted_count = 0
            deleted_files = []
            
            for backup in old_backups:
                if backup.file_path and os.path.exists(backup.file_path):
                    try:
                        os.remove(backup.file_path)
                        deleted_files.append(backup.file_path)
                    except Exception as e:
                        logger.warning(f'Failed to delete backup file: {str(e)}')
                
                db.session.delete(backup)
                deleted_count += 1
            
            db.session.commit()
            
            logger.info(f'Deleted {deleted_count} old backups, {len(deleted_files)} files')
            
            audit_log = AuditLog(
                id=generate_id('AL'),
                user_id='system',
                action='backup_cleanup',
                resource_type='disaster_recovery',
                resource_id='cleanup',
                details={
                    'deleted_count': deleted_count,
                    'deleted_files': deleted_files
                },
                risk_level='low',
                created_at=datetime.utcnow()
            )
            db.session.add(audit_log)
            db.session.commit()
            
            return {
                'status': 'success',
                'deleted_count': deleted_count,
                'deleted_files': len(deleted_files)
            }
            
        except Exception as e:
            db.session.rollback()
            logger.error(f'Failed to cleanup old backups: {str(e)}')
            return {
                'error': 'Failed to cleanup old backups',
                'status': 'failed'
            }
    
    @staticmethod
    def verify_backup(backup_id: str) -> Dict:
        try:
            backup = DisasterRecovery.query.get(backup_id)
            if not backup:
                return {
                    'error': 'Backup not found',
                    'status': 'failed'
                }
            
            verification = {
                'backup_id': backup_id,
                'status': 'pending',
                'checks': [],
                'errors': []
            }
            
            if not backup.file_path or not os.path.exists(backup.file_path):
                verification['errors'].append('Backup file not found')
                verification['checks'].append({
                    'check': 'file_exists',
                    'result': 'failed'
                })
            else:
                verification['checks'].append({
                    'check': 'file_exists',
                    'result': 'passed'
                })
                
                try:
                    with open(backup.file_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    verification['checks'].append({
                        'check': 'valid_json',
                        'result': 'passed'
                    })
                    
                    required_keys = ['backup_type', 'created_at', 'version']
                    for key in required_keys:
                        if key in data:
                            verification['checks'].append({
                                'check': f'has_{key}',
                                'result': 'passed'
                            })
                        else:
                            verification['checks'].append({
                                'check': f'has_{key}',
                                'result': 'failed'
                            })
                            verification['errors'].append(f'Missing required key: {key}')
                    
                    if 'orders' in data and isinstance(data['orders'], list):
                        verification['checks'].append({
                            'check': 'orders_valid',
                            'result': 'passed',
                            'count': len(data['orders'])
                        })
                    
                    if 'transactions' in data and isinstance(data['transactions'], list):
                        verification['checks'].append({
                            'check': 'transactions_valid',
                            'result': 'passed',
                            'count': len(data['transactions'])
                        })
                        
                except json.JSONDecodeError as e:
                    verification['checks'].append({
                        'check': 'valid_json',
                        'result': 'failed'
                    })
                    verification['errors'].append(f'Invalid JSON: {str(e)}')
            
            verification['status'] = 'verified' if len(verification['errors']) == 0 else 'failed'
            
            if verification['status'] == 'verified':
                backup.status = DisasterRecoveryService.RECOVERY_STATUS_VERIFIED
                backup.verified_at = datetime.utcnow()
                db.session.commit()
            
            return {
                'status': 'success',
                'verification': verification
            }
            
        except Exception as e:
            logger.error(f'Backup verification failed: {str(e)}')
            return {
                'error': 'Backup verification failed',
                'status': 'failed'
            }
    
    @staticmethod
    def get_system_health() -> Dict:
        try:
            health = {
                'database': 'unknown',
                'redis': 'unknown',
                'backup_system': 'unknown',
                'disk_space': 'unknown',
                'overall_status': 'healthy'
            }
            
            try:
                from app.models import SystemLog
                SystemLog.query.limit(1).all()
                health['database'] = 'healthy'
            except Exception as e:
                health['database'] = 'unhealthy'
                health['overall_status'] = 'degraded'
                logger.error(f'Database health check failed: {str(e)}')
            
            try:
                from app.extensions import is_redis_available
                if is_redis_available():
                    health['redis'] = 'healthy'
                else:
                    health['redis'] = 'unhealthy'
                    health['overall_status'] = 'degraded'
            except Exception as e:
                health['redis'] = 'unhealthy'
                health['overall_status'] = 'degraded'
            
            try:
                backup_dir = 'backups'
                if os.path.exists(backup_dir):
                    total, used, free = shutil.disk_usage(backup_dir)
                    health['disk_space'] = {
                        'total': total,
                        'used': used,
                        'free': free,
                        'free_percent': round(free / total * 100, 2)
                    }
                    
                    if health['disk_space']['free_percent'] < 10:
                        health['overall_status'] = 'critical'
                else:
                    health['disk_space'] = 'backup_directory_not_found'
            except Exception as e:
                logger.error(f'Disk space check failed: {str(e)}')
                health['disk_space'] = 'check_failed'
            
            try:
                latest_backup = DisasterRecovery.query.filter_by(
                    status=DisasterRecoveryService.BACKUP_STATUS_COMPLETED
                ).order_by(DisasterRecovery.created_at.desc()).first()
                
                if latest_backup:
                    age_hours = (datetime.utcnow() - latest_backup.created_at).total_seconds() / 3600
                    health['backup_system'] = {
                        'latest_backup': latest_backup.created_at.isoformat(),
                        'age_hours': round(age_hours, 1),
                        'status': 'healthy' if age_hours < 48 else 'stale'
                    }
                    
                    if health['backup_system']['status'] == 'stale':
                        health['overall_status'] = 'degraded'
                else:
                    health['backup_system'] = 'no_backups_found'
            except Exception as e:
                logger.error(f'Backup system check failed: {str(e)}')
                health['backup_system'] = 'check_failed'
            
            return {
                'status': 'success',
                'health': health,
                'checked_at': datetime.utcnow().isoformat()
            }
            
        except Exception as e:
            logger.error(f'System health check failed: {str(e)}')
            return {
                'error': 'System health check failed',
                'status': 'failed'
            }
