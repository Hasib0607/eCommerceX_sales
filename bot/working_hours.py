import os
from datetime import datetime, time
from zoneinfo import ZoneInfo


BUSINESS_TIMEZONE = os.getenv("BUSINESS_TIMEZONE", "Asia/Dhaka").strip()
BUSINESS_DAYS = os.getenv("BUSINESS_DAYS", "0,1,2,3,4,5,6").strip()
BUSINESS_HOURS_START = os.getenv("BUSINESS_HOURS_START", "09:00").strip()
BUSINESS_HOURS_END = os.getenv("BUSINESS_HOURS_END", "22:00").strip()


def _parse_days(days_str: str):
    days = set()
    for part in (days_str or "").split(","):
        part = part.strip()
        if part.isdigit():
            days.add(int(part))
    return days


def _parse_time(value: str):
    try:
        hh, mm = value.split(":")
        return time(hour=int(hh), minute=int(mm))
    except Exception:
        return time(hour=9, minute=0)


def get_local_now():
    return datetime.now(ZoneInfo(BUSINESS_TIMEZONE))


def is_within_working_hours():
    now = get_local_now()
    active_days = _parse_days(BUSINESS_DAYS)
    start_time = _parse_time(BUSINESS_HOURS_START)
    end_time = _parse_time(BUSINESS_HOURS_END)

    if now.weekday() not in active_days:
        return False

    current_t = now.time()
    return start_time <= current_t <= end_time


def working_hours_summary():
    now = get_local_now()
    return {
        "timezone": BUSINESS_TIMEZONE,
        "local_time": now.strftime("%Y-%m-%d %H:%M:%S"),
        "weekday": now.weekday(),
        "business_days": sorted(list(_parse_days(BUSINESS_DAYS))),
        "hours_start": BUSINESS_HOURS_START,
        "hours_end": BUSINESS_HOURS_END,
        "is_within_working_hours": is_within_working_hours(),
    }


def after_hours_reply_message():
    return (
        "জি 🙂 আমাদের অফিস টাইমের বাইরে মেসেজ করেছেন। "
        "আপনার মেসেজ আমরা পেয়েছি। খুব শীঘ্রই টিম থেকে যোগাযোগ করা হবে।"
    )


def handoff_after_hours_reply_message(address: str = ""):
    address_text = f" {address}" if address else ""
    return (
        f"আস্সালমুয়ালাইকুম{address_text} 🙂 আজকে office hour শেষ। "
        "কাল office hour-এর শুরুতেই sales team থেকে আপনাকে call করে বিস্তারিত তথ্য share করবে।"
    )
