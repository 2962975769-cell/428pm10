from app import create_app, db
from app.models import (
    ParkingLot, ParkingZone, ParkingSpace,
    Vehicle, ParkingOrder,
    PaymentTransaction, Invoice,
    User, Member, Blacklist,
    SystemLog, AuditLog, DisasterRecovery,
    PricingRule, ZonePricing,
    AbnormalBehavior, RecoveryRecord, Reconciliation
)

app = create_app()

@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'ParkingLot': ParkingLot,
        'ParkingZone': ParkingZone,
        'ParkingSpace': ParkingSpace,
        'Vehicle': Vehicle,
        'ParkingOrder': ParkingOrder,
        'PaymentTransaction': PaymentTransaction,
        'Invoice': Invoice,
        'User': User,
        'Member': Member,
        'Blacklist': Blacklist,
        'SystemLog': SystemLog,
        'AuditLog': AuditLog,
        'DisasterRecovery': DisasterRecovery,
        'PricingRule': PricingRule,
        'ZonePricing': ZonePricing,
        'AbnormalBehavior': AbnormalBehavior,
        'RecoveryRecord': RecoveryRecord,
        'Reconciliation': Reconciliation
    }

@app.cli.command()
def init_db():
    db.create_all()
    print('Database initialized!')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
