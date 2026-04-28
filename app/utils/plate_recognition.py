import re
import logging
from typing import List, Tuple, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

CHINESE_PROVINCES = {
    '京', '津', '冀', '晋', '蒙', '辽', '吉', '黑',
    '沪', '苏', '浙', '皖', '闽', '赣', '鲁', '豫',
    '鄂', '湘', '粤', '桂', '琼', '渝', '川', '贵',
    '云', '藏', '陕', '甘', '青', '宁', '新', '港',
    '澳', '台'
}

PLATE_PATTERNS = [
    re.compile(r'^[' + ''.join(CHINESE_PROVINCES) + r'][A-Z][A-Z0-9]{5}$'),
    re.compile(r'^[' + ''.join(CHINESE_PROVINCES) + r'][A-Z][A-Z0-9]{6}$'),
    re.compile(r'^WJ[' + ''.join(CHINESE_PROVINCES) + r']?[A-Z0-9]{5}$'),
    re.compile(r'^[A-Z]{2}[A-Z0-9]{5}$'),
]

CHAR_CONFUSION_MAP = {
    '0': ['O', 'D', 'Q'],
    'O': ['0', 'D', 'Q'],
    '1': ['I', 'L', 'T'],
    'I': ['1', 'L', 'T'],
    'L': ['1', 'I', 'T'],
    '2': ['Z'],
    'Z': ['2'],
    '5': ['S'],
    'S': ['5'],
    '8': ['B'],
    'B': ['8'],
    '6': ['G'],
    'G': ['6'],
    '9': ['Q', 'g'],
    'Q': ['9', '0', 'O'],
}

def validate_plate(plate: str) -> Tuple[bool, List[Dict]]:
    if not plate or not isinstance(plate, str):
        return False, [{'type': 'invalid_format', 'message': '车牌号格式无效'}]
    
    plate = plate.upper().strip().replace(' ', '').replace('-', '')
    issues = []
    
    if len(plate) < 7 or len(plate) > 8:
        issues.append({
            'type': 'invalid_length',
            'message': f'车牌号长度{len(plate)}位无效，应为7-8位',
            'length': len(plate)
        })
        return False, issues
    
    first_char = plate[0]
    if first_char not in CHINESE_PROVINCES and not plate.startswith('WJ'):
        issues.append({
            'type': 'invalid_province',
            'message': f'无效的省份简称: {first_char}',
            'char': first_char
        })
    
    if len(issues) > 0:
        return False, issues
    
    matches_pattern = any(pattern.match(plate) for pattern in PLATE_PATTERNS)
    if not matches_pattern:
        issues.append({
            'type': 'pattern_mismatch',
            'message': '车牌号格式不匹配',
            'plate': plate
        })
        return False, issues
    
    return True, issues

def correct_plate(plate: str) -> str:
    if not plate:
        return ''
    
    plate = plate.upper().strip().replace(' ', '').replace('-', '')
    
    if len(plate) < 2:
        return plate
    
    chars = list(plate)
    
    if chars[0] in CHAR_CONFUSION_MAP:
        for confused in CHAR_CONFUSION_MAP[chars[0]]:
            if confused in CHINESE_PROVINCES:
                pass
    
    for i in range(1, len(chars)):
        char = chars[i]
        if i == 1:
            if char in ['0', 'O', 'Q', 'D']:
                if char == '0':
                    chars[i] = 'O'
            elif char in ['1', 'I', 'L', 'T']:
                if char == '1' or char == 'I' or char == 'T':
                    chars[i] = 'L'
        else:
            if char in ['O', 'Q', 'D']:
                chars[i] = '0'
            elif char in ['I', 'L', 'T']:
                chars[i] = '1'
            elif char == 'Z':
                chars[i] = '2'
            elif char == 'S':
                chars[i] = '5'
            elif char == 'B':
                chars[i] = '8'
            elif char == 'G':
                chars[i] = '6'
    
    return ''.join(chars)

def generate_plate_variants(plate: str) -> List[str]:
    if not plate:
        return []
    
    plate = plate.upper().strip().replace(' ', '')
    variants = set()
    variants.add(plate)
    
    def backtrack(pos: int, current: List[str]):
        if pos == len(plate):
            variants.add(''.join(current))
            return
        
        char = plate[pos]
        current.append(char)
        backtrack(pos + 1, current)
        current.pop()
        
        if char in CHAR_CONFUSION_MAP:
            for alt_char in CHAR_CONFUSION_MAP[char]:
                current.append(alt_char)
                backtrack(pos + 1, current)
                current.pop()
    
    backtrack(0, [])
    
    return list(variants)

def calculate_plate_similarity(plate1: str, plate2: str) -> float:
    if not plate1 or not plate2:
        return 0.0
    
    plate1 = plate1.upper().strip().replace(' ', '')
    plate2 = plate2.upper().strip().replace(' ', '')
    
    if plate1 == plate2:
        return 1.0
    
    if len(plate1) != len(plate2):
        return _levenshtein_similarity(plate1, plate2)
    
    matches = 0
    total = len(plate1)
    
    for i in range(total):
        c1, c2 = plate1[i], plate2[i]
        if c1 == c2:
            matches += 1
        elif _are_confusable_chars(c1, c2):
            matches += 0.7
        else:
            matches += 0
    
    return matches / total

def _levenshtein_similarity(s1: str, s2: str) -> float:
    if len(s1) == 0 and len(s2) == 0:
        return 1.0
    if len(s1) == 0 or len(s2) == 0:
        return 0.0
    
    m, n = len(s1), len(s2)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if s1[i-1] == s2[j-1]:
                cost = 0
            elif _are_confusable_chars(s1[i-1], s2[j-1]):
                cost = 0.3
            else:
                cost = 1
            dp[i][j] = min(
                dp[i-1][j] + 1,
                dp[i][j-1] + 1,
                dp[i-1][j-1] + cost
            )
    
    max_len = max(m, n)
    return 1.0 - dp[m][n] / max_len

def _are_confusable_chars(c1: str, c2: str) -> bool:
    c1, c2 = c1.upper(), c2.upper()
    if c1 == c2:
        return True
    if c1 in CHAR_CONFUSION_MAP and c2 in CHAR_CONFUSION_MAP[c1]:
        return True
    if c2 in CHAR_CONFUSION_MAP and c1 in CHAR_CONFUSION_MAP[c2]:
        return True
    return False

def extract_plate_from_text(text: str) -> Optional[str]:
    if not text:
        return None
    
    text = text.upper().strip()
    
    patterns = [
        r'[' + ''.join(CHINESE_PROVINCES) + r'][A-Z][A-Z0-9]{5,6}',
        r'WJ[A-Z0-9]{5,7}',
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, text)
        if matches:
            return matches[0]
    
    return None

def normalize_plate(plate: str) -> str:
    if not plate:
        return ''
    
    plate = plate.upper().strip()
    plate = re.sub(r'[\s\-_\.]+', '', plate)
    
    return plate
