from datetime import date
from typing import Any

import httpx

from backend.app.core.config import GROQ_API_KEY
from backend.app.models import ActionType, WhatsAppLanguage

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"
DEFAULT_SCHOOL_NAME = "Horizon International Academy"


def _format_date(value: date | str) -> str:
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return value.strftime("%A, %d %B %Y")


def _resolve_language(
    language: WhatsAppLanguage | str | None,
    details: dict[str, Any],
) -> WhatsAppLanguage:
    candidate = language or details.get("default_whatsapp_lang", "ENGLISH")
    if isinstance(candidate, WhatsAppLanguage):
        return candidate
    try:
        return WhatsAppLanguage(str(candidate).strip().upper())
    except ValueError as exc:
        raise ValueError(f"Unsupported WhatsApp language: {candidate}") from exc


def _english_message(message_type: ActionType, details: dict[str, Any]) -> str:
    school_name = details.get("school_name", DEFAULT_SCHOOL_NAME)
    if message_type == ActionType.ABSENCE_ALERT:
        return (
            f"Assalamu Alaikum, {details['parent_name']}. This is {school_name}. "
            f"{details['student_name']} (Grade {details['grade_level']}-{details['section']}) "
            f"was marked absent on {_format_date(details['target_date'])}. "
            "Please reply with the reason for the absence. Thank you."
        )
    if message_type == ActionType.PTM_INVITE:
        return (
            f"Assalamu Alaikum, {details['parent_name']}. {school_name} warmly invites you "
            f"to a parent-teacher meeting for {details['student_name']} on "
            f"{_format_date(details['target_date'])}, {details['time_window']}, at room "
            f"{details['room_number']}. We look forward to seeing you."
        )
    if message_type == ActionType.FEE_REMINDER:
        fee_status = str(details["fee_status"]).lower()
        return (
            f"Assalamu Alaikum, {details['parent_name']}. A courteous reminder from "
            f"{school_name}: {details['student_name']}'s school fee installment is "
            f"{fee_status}. Please contact the school office if you have already paid "
            "or need assistance. Thank you."
        )
    if message_type == ActionType.PROXY_NOTICE:
        return (
            f"Assalamu Alaikum, {details['teacher_name']}. {school_name} has assigned you "
            f"a substitute period: Period {details['period_number']} "
            f"({details['start_time']}–{details['end_time']}), Grade "
            f"{details['grade_level']}-{details['section']}, room {details['room_number']}, "
            f"{details['subject_name']}. Please confirm with the school office."
        )
    raise ValueError(f"Unsupported WhatsApp message type: {message_type}")


def _roman_urdu_message(message_type: ActionType, details: dict[str, Any]) -> str:
    school_name = details.get("school_name", DEFAULT_SCHOOL_NAME)
    if message_type == ActionType.ABSENCE_ALERT:
        return (
            f"Assalam-o-Alaikum, {details['parent_name']}. {school_name} se ittila di jati hai "
            f"ke aap ka bacha/bachi {details['student_name']} (Class "
            f"{details['grade_level']}-{details['section']}) aaj "
            f"{_format_date(details['target_date'])} ko school mein ghair-hazir raha/rahi. "
            "Bara-e-karam ghair-hazri ki wajah se agah farma dein. Shukriya."
        )
    if message_type == ActionType.PTM_INVITE:
        return (
            f"Assalam-o-Alaikum, {details['parent_name']}. {school_name} aap ko "
            f"{details['student_name']} ke parent-teacher meeting ke liye "
            f"{_format_date(details['target_date'])}, {details['time_window']} par, "
            f"room {details['room_number']} mein shirkat ki dawat deta hai. Aap ki amad "
            "hamare liye khushi ka sabab hogi. Shukriya."
        )
    if message_type == ActionType.FEE_REMINDER:
        fee_status = str(details["fee_status"]).lower()
        return (
            f"Assalam-o-Alaikum, {details['parent_name']}. {school_name} ki taraf se "
            f"moadabana yaad dehani: {details['student_name']} ki school fee ki qist "
            f"{fee_status} hai. Agar aap fee jama karwa chuke hain ya madad chahiye to "
            "school office se rabta karein. Shukriya."
        )
    if message_type == ActionType.PROXY_NOTICE:
        return (
            f"Assalam-o-Alaikum, {details['teacher_name']}. {school_name} ne aap ko "
            f"substitute period diya hai: Period {details['period_number']} "
            f"({details['start_time']} se {details['end_time']}), Class "
            f"{details['grade_level']}-{details['section']}, room {details['room_number']}, "
            f"mazmoon {details['subject_name']}. Bara-e-karam school office se tasdeeq kar lein."
        )
    raise ValueError(f"Unsupported WhatsApp message type: {message_type}")


def _fallback_message(
    message_type: ActionType,
    details: dict[str, Any],
    language: WhatsAppLanguage,
) -> str:
    english = _english_message(message_type, details)
    if language == WhatsAppLanguage.ENGLISH:
        return english
    roman_urdu = _roman_urdu_message(message_type, details)
    if language == WhatsAppLanguage.ROMAN_URDU:
        return roman_urdu
    return f"{english}\n\nRoman Urdu:\n{roman_urdu}"


def _generate_with_groq(
    message_type: ActionType,
    details: dict[str, Any],
    language: WhatsAppLanguage,
) -> str:
    if language == WhatsAppLanguage.ENGLISH:
        language_instruction = "Write in professional English."
    elif language == WhatsAppLanguage.ROMAN_URDU:
        language_instruction = (
            "Write natural, polite Pakistani Roman Urdu using Latin letters only; "
            "do not use Urdu script."
        )
    else:
        language_instruction = (
            "Write one concise bilingual message with an English version followed by "
            "a natural Pakistani Roman Urdu version using Latin letters only."
        )
    prompt = (
        "Write one concise, polite WhatsApp message for a Pakistani K-12 school. "
        "Use only the supplied facts, do not invent information, and return only the message text. "
        f"{language_instruction} Message type: {message_type.value}. Details: {details}"
    )
    try:
        response = httpx.post(
            GROQ_CHAT_COMPLETIONS_URL,
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={
                "model": GROQ_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You draft factual, respectful school WhatsApp messages in the "
                            "requested language and format."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 320,
            },
            timeout=15.0,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError("The configured Groq message-drafting request failed") from exc

    try:
        message = response.json()["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RuntimeError("Groq returned an invalid message-drafting response") from exc
    if not message:
        raise RuntimeError("Groq returned an empty message")
    return message[:2000]


def draft_message(
    message_type: ActionType,
    details: dict[str, Any],
    *,
    language: WhatsAppLanguage | str | None = None,
) -> str:
    resolved_language = _resolve_language(language, details)
    if GROQ_API_KEY:
        return _generate_with_groq(message_type, details, resolved_language)
    return _fallback_message(message_type, details, resolved_language)


def draft_absence_alert(
    *,
    parent_name: str,
    student_name: str,
    grade_level: int,
    section: str,
    target_date: date,
    language: WhatsAppLanguage | str | None = None,
    school_name: str = DEFAULT_SCHOOL_NAME,
) -> str:
    return draft_message(
        ActionType.ABSENCE_ALERT,
        {
            "parent_name": parent_name,
            "student_name": student_name,
            "grade_level": grade_level,
            "section": section,
            "target_date": target_date.isoformat(),
            "school_name": school_name,
        },
        language=language,
    )


def draft_ptm_invite(
    *,
    parent_name: str,
    student_name: str,
    target_date: date,
    time_window: str,
    room_number: str,
    language: WhatsAppLanguage | str | None = None,
    school_name: str = DEFAULT_SCHOOL_NAME,
) -> str:
    return draft_message(
        ActionType.PTM_INVITE,
        {
            "parent_name": parent_name,
            "student_name": student_name,
            "target_date": target_date.isoformat(),
            "time_window": time_window,
            "room_number": room_number,
            "school_name": school_name,
        },
        language=language,
    )


def draft_fee_reminder(
    *,
    parent_name: str,
    student_name: str,
    fee_status: str,
    language: WhatsAppLanguage | str | None = None,
    school_name: str = DEFAULT_SCHOOL_NAME,
) -> str:
    return draft_message(
        ActionType.FEE_REMINDER,
        {
            "parent_name": parent_name,
            "student_name": student_name,
            "fee_status": fee_status,
            "school_name": school_name,
        },
        language=language,
    )


def draft_proxy_notice(
    *,
    teacher_name: str,
    period_number: int,
    start_time: str,
    end_time: str,
    grade_level: int,
    section: str,
    room_number: str,
    subject_name: str,
    language: WhatsAppLanguage | str | None = None,
    school_name: str = DEFAULT_SCHOOL_NAME,
) -> str:
    return draft_message(
        ActionType.PROXY_NOTICE,
        {
            "teacher_name": teacher_name,
            "period_number": period_number,
            "start_time": start_time,
            "end_time": end_time,
            "grade_level": grade_level,
            "section": section,
            "room_number": room_number,
            "subject_name": subject_name,
            "school_name": school_name,
        },
        language=language,
    )
