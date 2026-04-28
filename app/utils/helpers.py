import uuid
import json
import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import re

logger = logging.getLogger(__name__)

def generate_id(prefix: str = '') -> str:
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    unique_suffix = uuid.uuid4().hex[:8].upper()
    if prefix:
        return f"{prefix}{timestamp}{unique_suffix}"
    return f"{timestamp}{unique_suffix}"

def format_amount(amount: Decimal, decimals: int = 2) -> str:
    if amount is None:
        return '0.00'
    quantize_str = '0.' + '0' * decimals
    return str(amount.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP))

def parse_decimal(value) -> Decimal:
    if value is None:
        return Decimal('0')
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))

def calculate_duration(start_time: datetime, end_time: datetime = None) -> int:
    if end_time is None:
        end_time = datetime.utcnow()
    
    if start_time > end_time:
        logger.warning(f"Start time {start_time} is after end time {end_time}")
        return 0
    
    delta = end_time - start_time
    total_minutes = int(delta.total_seconds() / 60)
    
    if delta.total_seconds() % 60 > 0:
        total_minutes += 1
    
    return max(0, total_minutes)

def get_peak_hours(config: Dict = None) -> List[Tuple[datetime.time, datetime.time]]:
    default_peaks = [
        (datetime.strptime('07:30', '%H:%M').time(), datetime.strptime('09:30', '%H:%M').time()),
        (datetime.strptime('17:00', '%H:%M').time(), datetime.strptime('19:30', '%H:%M').time()),
    ]
    
    if config and 'peak_hours' in config:
        try:
            peaks = []
            for period in config['peak_hours']:
                start = datetime.strptime(period['start'], '%H:%M').time()
                end = datetime.strptime(period['end'], '%H:%M').time()
                peaks.append((start, end))
            return peaks
        except (ValueError, KeyError) as e:
            logger.warning(f"Invalid peak hours config: {e}")
    
    return default_peaks

def is_peak_hour(check_time: datetime = None, config: Dict = None) -> bool:
    if check_time is None:
        check_time = datetime.utcnow()
    
    current_time = check_time.time()
    peak_periods = get_peak_hours(config)
    
    for start, end in peak_periods:
        if start <= current_time <= end:
            return True
    
    return False

def is_weekend(check_date: datetime = None) -> bool:
    if check_date is None:
        check_date = datetime.utcnow()
    
    return check_date.weekday() >= 5

def is_holiday(check_date: datetime = None, holiday_config: Dict = None) -> bool:
    if check_date is None:
        check_date = datetime.utcnow()
    
    date_str = check_date.strftime('%Y-%m-%d')
    
    if holiday_config and 'holidays' in holiday_config:
        if date_str in holiday_config['holidays']:
            return True
    
    if is_weekend(check_date):
        return True
    
    return False

def parse_time_slot(time_slot_str: str) -> Optional[Tuple[datetime.time, datetime.time]]:
    if not time_slot_str:
        return None
    
    pattern = r'^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$'
    match = re.match(pattern, time_slot_str.strip())
    
    if not match:
        return None
    
    try:
        start_hour = int(match.group(1))
        start_minute = int(match.group(2))
        end_hour = int(match.group(3))
        end_minute = int(match.group(4))
        
        if not (0 <= start_hour <= 23 and 0 <= start_minute <= 59):
            return None
        if not (0 <= end_hour <= 23 and 0 <= end_minute <= 59):
            return None
        
        start_time = datetime.time(datetime.now().replace(hour=start_hour, minute=start_minute))
        end_time = datetime.time(datetime.now().replace(hour=end_hour, minute=end_minute))
        
        return (start_time, end_time)
    except ValueError:
        return None

def add_months(start_date: datetime, months: int) -> datetime:
    month = start_date.month - 1 + months
    year = start_date.year + month // 12
    month = month % 12 + 1
    day = min(start_date.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month-1])
    
    return start_date.replace(year=year, month=month, day=day)

def add_days_safe(start_date: datetime, days: int) -> datetime:
    try:
        return start_date + timedelta(days=days)
    except OverflowError:
        logger.error(f"Date overflow: adding {days} days to {start_date}")
        if days > 0:
            return datetime.max
        return datetime.min

def get_date_range(start_date: datetime, end_date: datetime) -> List[datetime.date]:
    if start_date > end_date:
        return []
    
    dates = []
    current = start_date.date()
    end = end_date.date()
    
    while current <= end:
        dates.append(current)
        current += timedelta(days=1)
    
    return dates

def safe_json_loads(json_str: str, default=None):
    if not json_str:
        return default
    
    try:
        return json.loads(json_str)
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"JSON parse error: {e}")
        return default

def safe_json_dumps(obj, default=None) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as e:
        logger.warning(f"JSON serialize error: {e}")
        return default or '{}'

def truncate_string(s: str, max_length: int, suffix: str = '...') -> str:
    if not s or len(s) <= max_length:
        return s
    
    if len(suffix) >= max_length:
        return suffix[:max_length]
    
    return s[:max_length - len(suffix)] + suffix

def validate_phone(phone: str) -> bool:
    if not phone:
        return False
    
    phone = re.sub(r'[\s\-_\(\)]', '', phone)
    
    patterns = [
        r'^1[3-9]\d{9}$',
        r'^\+861[3-9]\d{9}$',
        r'^00861[3-9]\d{9}$',
    ]
    
    return any(re.match(pattern, phone) for pattern in patterns)

def validate_email(email: str) -> bool:
    if not email:
        return False
    
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))

def validate_amount(amount_str: str, min_value: Decimal = None, max_value: Decimal = None) -> Tuple[bool, Optional[Decimal], str]:
    if not amount_str:
        return False, None, '金额不能为空'
    
    try:
        amount = Decimal(str(amount_str))
    except (InvalidOperation, ValueError):
        return False, None, '金额格式无效'
    
    if amount < 0:
        return False, None, '金额不能为负数'
    
    if min_value is not None and amount < min_value:
        return False, None, f'金额不能小于{min_value}'
    
    if max_value is not None and amount > max_value:
        return False, None, f'金额不能大于{max_value}'
    
    return True, amount, '验证通过'

def mask_string(s: str, start: int = 2, end: int = 2, mask_char: str = '*') -> str:
    if not s:
        return ''
    
    if len(s) <= start + end:
        return mask_char * len(s)
    
    return s[:start] + mask_char * (len(s) - start - end) + s[-end:]

def merge_dicts(base: Dict, override: Dict) -> Dict:
    result = base.copy()
    
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = merge_dicts(result[key], value)
        else:
            result[key] = value
    
    return result
