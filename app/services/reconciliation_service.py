from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
import json
import logging

from app.extensions import db, redis_client
from app.models import (
    PaymentTransaction, Reconciliation, ParkingOrder, Invoice, AuditLog
)
from app.utils.helpers import generate_id

logger = logging.getLogger(__name__)

class ReconciliationService:
    RECONCILIATION_STATUS_PENDING = 'pending'
    RECONCILIATION_STATUS_MATCHED = 'matched'
    RECONCILIATION_STATUS_UNMATCHED = 'unmatched'
    RECONCILIATION_STATUS_RESOLVED = 'resolved'
    
    @staticmethod
    def create_daily_reconciliation(date: datetime = None) -> Dict:
        if date is None:
            date = datetime.utcnow().date() - timedelta(days=1)
        
        start_time = datetime.combine(date, datetime.min.time())
        end_time = datetime.combine(date + timedelta(days=1), datetime.min.time())
        
        transactions = PaymentTransaction.query.filter(
            PaymentTransaction.paid_at >= start_time,
            PaymentTransaction.paid_at < end_time,
            PaymentTransaction.status == 'success'
        ).all()
        
        total_amount = sum(t.final_amount for t in transactions)
        total_count = len(transactions)
        
        by_method = {}
        for t in transactions:
            if t.payment_method not in by_method:
                by_method[t.payment_method] = {'count': 0, 'amount': Decimal('0')}
            by_method[t.payment_method]['count'] += 1
            by_method[t.payment_method]['amount'] += t.final_amount
        
        reconciliation = Reconciliation(
            id=generate_id('RC'),
            reconciliation_date=date,
            reconciliation_type='daily',
            status=ReconciliationService.RECONCILIATION_STATUS_PENDING,
            total_transactions=total_count,
            total_amount=total_amount,
            by_payment_method=by_method,
            created_at=datetime.utcnow()
        )
        
        db.session.add(reconciliation)
        db.session.commit()
        
        logger.info(f'Created daily reconciliation for {date}: {total_count} transactions, {total_amount} amount')
        
        return reconciliation.to_dict()
    
    @staticmethod
    def reconcile_transaction(transaction_id: str, external_record: Dict) -> Dict:
        transaction = PaymentTransaction.query.get(transaction_id)
        if not transaction:
            return {'error': 'Transaction not found', 'status': 'failed'}
        
        result = {
            'transaction_id': transaction_id,
            'is_matched': False,
            'differences': [],
            'status': 'pending'
        }
        
        external_amount = Decimal(str(external_record.get('amount', '0')))
        external_status = external_record.get('status', 'unknown')
        external_transaction_no = external_record.get('transaction_no', '')
        
        if transaction.final_amount != external_amount:
            result['differences'].append({
                'field': 'amount',
                'system_value': float(transaction.final_amount),
                'external_value': float(external_amount),
                'difference': float(transaction.final_amount - external_amount)
            })
        
        if transaction.status != external_status and external_status != 'unknown':
            result['differences'].append({
                'field': 'status',
                'system_value': transaction.status,
                'external_value': external_status
            })
        
        if transaction.transaction_no and external_transaction_no:
            if transaction.transaction_no != external_transaction_no:
                result['differences'].append({
                    'field': 'transaction_no',
                    'system_value': transaction.transaction_no,
                    'external_value': external_transaction_no
                })
        
        result['is_matched'] = len(result['differences']) == 0
        
        if result['is_matched']:
            transaction.reconciliation_status = 'matched'
            result['status'] = 'matched'
        else:
            transaction.reconciliation_status = 'unmatched'
            result['status'] = 'unmatched'
            
            ReconciliationService._flag_unmatched_transaction(transaction, result['differences'])
        
        db.session.commit()
        
        return result
    
    @staticmethod
    def _flag_unmatched_transaction(transaction: PaymentTransaction, differences: List[Dict]):
        audit_log = AuditLog(
            id=generate_id('AL'),
            user_id='system',
            action='reconciliation_issue',
            resource_type='payment_transaction',
            resource_id=transaction.id,
            details={
                'differences': differences,
                'transaction_amount': float(transaction.final_amount),
                'payment_method': transaction.payment_method
            },
            risk_level='medium',
            created_at=datetime.utcnow()
        )
        db.session.add(audit_log)
    
    @staticmethod
    def get_unmatched_transactions(reconciliation_id: str = None) -> List[Dict]:
        query = PaymentTransaction.query.filter_by(reconciliation_status='unmatched')
        
        if reconciliation_id:
            query = query.filter(PaymentTransaction.reconciliation_id == reconciliation_id)
        
        transactions = query.order_by(PaymentTransaction.paid_at.desc()).all()
        
        return [
            {
                'id': t.id,
                'order_id': t.order_id,
                'payment_method': t.payment_method,
                'amount': float(t.final_amount),
                'status': t.status,
                'paid_at': t.paid_at.isoformat() if t.paid_at else None,
                'reconciliation_status': t.reconciliation_status
            }
            for t in transactions
        ]
    
    @staticmethod
    def resolve_unmatched_transaction(
        transaction_id: str, 
        resolution: str,
        resolved_by: str,
        notes: str = None
    ) -> Dict:
        transaction = PaymentTransaction.query.get(transaction_id)
        if not transaction:
            return {'error': 'Transaction not found', 'status': 'failed'}
        
        transaction.reconciliation_status = 'resolved'
        transaction.reconciliation_notes = notes
        
        audit_log = AuditLog(
            id=generate_id('AL'),
            user_id=resolved_by,
            action='reconciliation_resolve',
            resource_type='payment_transaction',
            resource_id=transaction.id,
            details={
                'resolution': resolution,
                'notes': notes
            },
            risk_level='low',
            created_at=datetime.utcnow()
        )
        db.session.add(audit_log)
        db.session.commit()
        
        return {
            'status': 'resolved',
            'transaction_id': transaction_id,
            'resolution': resolution,
            'resolved_by': resolved_by
        }
    
    @staticmethod
    def generate_reconciliation_report(
        start_date: datetime, 
        end_date: datetime,
        lot_id: str = None
    ) -> Dict:
        query = Reconciliation.query.filter(
            Reconciliation.reconciliation_date >= start_date,
            Reconciliation.reconciliation_date <= end_date
        )
        
        if lot_id:
            query = query.filter_by(lot_id=lot_id)
        
        reconciliations = query.order_by(Reconciliation.reconciliation_date).all()
        
        total_transactions = sum(r.total_transactions for r in reconciliations)
        total_amount = sum(r.total_amount for r in reconciliations)
        
        matched_count = sum(1 for r in reconciliations if r.status == 'matched')
        unmatched_count = sum(1 for r in reconciliations if r.status == 'unmatched')
        
        return {
            'period': {
                'start': start_date.isoformat(),
                'end': end_date.isoformat()
            },
            'summary': {
                'total_reconciliations': len(reconciliations),
                'total_transactions': total_transactions,
                'total_amount': float(total_amount),
                'matched_count': matched_count,
                'unmatched_count': unmatched_count,
                'match_rate': matched_count / len(reconciliations) if reconciliations else 0
            },
            'daily_details': [
                {
                    'date': r.reconciliation_date.isoformat(),
                    'transactions': r.total_transactions,
                    'amount': float(r.total_amount),
                    'status': r.status
                }
                for r in reconciliations
            ]
        }
    
    @staticmethod
    def check_threshold_alerts() -> List[Dict]:
        alerts = []
        
        today = datetime.utcnow().date()
        yesterday = today - timedelta(days=1)
        day_before = yesterday - timedelta(days=1)
        
        yesterday_rec = Reconciliation.query.filter_by(
            reconciliation_date=yesterday,
            reconciliation_type='daily'
        ).first()
        
        day_before_rec = Reconciliation.query.filter_by(
            reconciliation_date=day_before,
            reconciliation_type='daily'
        ).first()
        
        if yesterday_rec and day_before_rec:
            if day_before_rec.total_amount > 0:
                change_rate = (yesterday_rec.total_amount - day_before_rec.total_amount) / day_before_rec.total_amount
                
                if abs(change_rate) > 0.3:
                    alerts.append({
                        'type': 'abnormal_volume',
                        'severity': 'medium',
                        'message': f'交易量异常波动，变化率: {change_rate:.2%}',
                        'yesterday_amount': float(yesterday_rec.total_amount),
                        'day_before_amount': float(day_before_rec.total_amount),
                        'change_rate': float(change_rate)
                    })
        
        unmatched = ReconciliationService.get_unmatched_transactions()
        if len(unmatched) > 10:
            alerts.append({
                'type': 'high_unmatched',
                'severity': 'high',
                'message': f'存在{len(unmatched)}笔未对账交易，超过阈值',
                'unmatched_count': len(unmatched)
            })
        
        return alerts
