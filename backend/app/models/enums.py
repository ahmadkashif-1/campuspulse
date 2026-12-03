from enum import Enum


class Role(str, Enum):
    PRINCIPAL = "PRINCIPAL"
    TEACHER = "TEACHER"
    PARENT = "PARENT"


class Wing(str, Enum):
    JUNIOR = "JUNIOR"
    SENIOR = "SENIOR"
    BOTH = "BOTH"


class FeeStatus(str, Enum):
    PAID = "PAID"
    PENDING = "PENDING"
    OVERDUE = "OVERDUE"


class DayOfWeek(str, Enum):
    MONDAY = "MONDAY"
    TUESDAY = "TUESDAY"
    WEDNESDAY = "WEDNESDAY"
    THURSDAY = "THURSDAY"
    FRIDAY = "FRIDAY"


class AttendanceStatus(str, Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LATE = "LATE"


class ProxyStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ActionType(str, Enum):
    ABSENCE_ALERT = "ABSENCE_ALERT"
    PTM_INVITE = "PTM_INVITE"
    FEE_REMINDER = "FEE_REMINDER"
    PROXY_NOTICE = "PROXY_NOTICE"


class ActionStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    SENT = "SENT"
    DISMISSED = "DISMISSED"


class WhatsAppLanguage(str, Enum):
    ENGLISH = "ENGLISH"
    ROMAN_URDU = "ROMAN_URDU"
    BILINGUAL = "BILINGUAL"
