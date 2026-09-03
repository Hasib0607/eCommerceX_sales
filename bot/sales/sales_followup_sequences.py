"""
Sales follow-up sequences, buyer-type routing, lost-lead rescue, handoff outcome
classification, and auto-escalation logic.

Implements audit items:
  #15  Day 0 -> 1 -> 3 -> 7 -> 15 follow-up sequence
  #19  Handoff Outcome Classification
  #20  Auto-escalation / Back-to-bot detection
  #22  Lost Lead Rescue (price / trust / silent)
  #36  Follow-up by Buyer Type
  #39  Sales Analytics Action Loop
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# #15  Day-based follow-up sequence templates
# Three paths: new lead (cold), warm lead, post-demo lead
# ---------------------------------------------------------------------------

DAY_SEQUENCE_NEW_LEAD: dict[int, str] = {
    0: (
        "\u09b8\u09cd\u09ac\u09be\u0997\u09a4\u09ae! \u0986\u09aa\u09a8\u09bf \u09af\u09be \u099c\u09be\u09a8\u09a4\u09c7 \u099a\u09be\u09a8 \u09a4\u09be \u09ac\u09b2\u09c1\u09a8 \u2014 "
        "\u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c, \u09ab\u09bf\u099a\u09be\u09b0, \u09ac\u09be \u0995\u09cb\u09a8 \u09a7\u09b0\u09a8\u09c7\u09b0 \u09b8\u09be\u0987\u099f \u09a6\u09b0\u0995\u09be\u09b0 "
        "\u09af\u09c7\u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8\u09c7\u0987 \u0986\u09ae\u09bf \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09ac\u09cb \ud83d\ude0a"
    ),
    1: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0997\u09a4\u0995\u09be\u09b2 \u0995\u09a5\u09be \u09b9\u09af\u09bc\u09c7\u099b\u09bf\u09b2 \u2014 \u0986\u09aa\u09a8\u09be\u09b0 \u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8 \u09a5\u09be\u0995\u09b2\u09c7 "
        "\u09ac\u09b2\u09c1\u09a8, \u0986\u09ae\u09bf \u0986\u099b\u09bf\u0964 eBitans-\u098f \u09a8\u09a4\u09c1\u09a8 \u09b8\u09be\u0987\u099f \u0996\u09cb\u09b2\u09be \u09b8\u09be\u09a7\u09be\u09b0\u09a3\u09a4 "
        "1\u20132 \u09a6\u09bf\u09a8\u09c7\u0987 \u09b9\u09af\u09bc\u09c7 \u09af\u09be\u09af\u09bc \ud83d\ude4c"
    ),
    3: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09ae\u09a4\u09cb \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09af\u09bc\u09c0\u09a6\u09c7\u09b0 \u09b8\u09be\u09a5\u09c7 \u0986\u09ae\u09b0\u09be \u09aa\u09cd\u09b0\u09a4\u09bf\u09a6\u09bf\u09a8 \u0995\u09be\u099c \u0995\u09b0\u09bf\u0964 "
        "\u099a\u09be\u0987\u09b2\u09c7 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 \u09ae\u09c7\u09b0\u09bf\u09a8\u09be/\u09a4\u09be\u09a8\u09ad\u09bf\u09b0/\u09ab\u09cd\u09af\u09be\u09b6\u09a8 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09af\u09bc\u09c0 \u09a6\u09c7\u09b0 success story \u09a6\u09c7\u0996\u09be\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u0964 "
        "\u0986\u09aa\u09a8\u09bf \u0995\u09cb\u09a8 \u0996\u09be\u09a4\u09c7 \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u0995\u09b0\u099b\u09c7\u09a8?"
    ),
    7: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09be\u09a5\u09c7 \u0995\u09a5\u09be \u09b9\u09af\u09bc\u09c7\u099b\u09bf\u09b2 \u09ae\u09be\u09a8\u09c7 \u09ac\u09c1\u099d\u09a4\u09c7 \u09aa\u09be\u09b0\u099b\u09bf \u0986\u09aa\u09a8\u09bf "
        "\u099c\u09bf\u09a8\u09bf\u09b8\u099f\u09be \u09b8\u09bf\u09b0\u09bf\u09af\u09bc\u09b8\u09b2\u09bf \u09ad\u09be\u09ac\u099b\u09c7\u09a8\u0964 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7 \u09b0\u09c7\u099c\u09bf\u09b8\u09cd\u099f\u09cd\u09b0\u09c7\u09b6\u09a8 \u09a8\u09bf\u09b2\u09c7 "
        "\u09ac\u09be\u09dc\u09a4\u09bf 1 \u09ae\u09be\u09b8 free \u09a6\u09bf\u09af\u09bc\u09c7 \u09a6\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf \u2014 \u09b8\u09cd\u09aa\u09c7\u09b6\u09be\u09b2 \u0985\u09ab\u09be\u09b0 \u09b6\u09c1\u09a7\u09c1 \u098f\u0987 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7\u09b0 \u099c\u09a8\u09cd\u09af\u0964 "
        "\u0986\u0997\u09cd\u09b0\u09b9\u09c0 \u09b9\u09b2\u09c7 \u09a6\u09bf\u09a8 \u099c\u09be\u09a8\u09be\u09a8 \ud83d\ude0a"
    ),
    15: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u098f\u0987 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 \u0995\u09be\u099b\u09c7 \u09a8\u09a4\u09c1\u09a8 \u09b8\u09be\u0987\u099f \u09ac\u09be\u09a8\u09be\u09a8\u09cb\u09b0 \u09b8\u09c1\u09af\u09cb\u0997 \u0986\u099b\u09c7\u0964 "
        "\u0986\u09aa\u09a8\u09be\u09b0 \u09af\u09a6\u09bf \u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8 \u09a5\u09be\u0995\u09c7 \u09ac\u09be \u09a6\u09c7\u09b0\u09bf \u09b9\u09af\u09bc\u09c7\u099b\u09c7 \u09b8\u09a4\u09cd\u09af\u09bf\u0995\u09be\u09b0\u09c7\u09b0 \u0995\u09cb\u09a8\u09cb \u0995\u09be\u09b0\u09a3 \u0986\u099b\u09c7 "
        "\u09b9\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8 \u2014 \u0986\u09ae\u09bf \u09b8\u09ae\u09be\u09a7\u09be\u09a8 \u0995\u09b0\u09c7 \u09a6\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09ac\u09cb \ud83d\ude4c"
    ),
}

DAY_SEQUENCE_WARM_LEAD: dict[int, str] = {
    0: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09be\u09a5\u09c7 \u0986\u09b2\u09cb\u099a\u09a8\u09be\u099f\u09be \u09ad\u09be\u09b2\u09cb\u0987 \u09b9\u09af\u09bc\u09c7\u099b\u09bf\u09b2\u0964 \u0986\u09aa\u09a8\u09bf \u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c "
        "\u09a8\u09bf\u09af\u09bc\u09c7 \u0986\u09b0\u09cb \u099c\u09be\u09a8\u09a4\u09c7 \u099a\u09be\u0987\u09b2\u09c7 \u098f\u0996\u09a8\u0987 \u09ac\u09b2\u09c1\u09a8 \ud83d\ude0a"
    ),
    1: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09be\u09a5\u09c7 \u0995\u09a5\u09be \u09b9\u09af\u09bc\u09c7\u099b\u09bf\u09b2\u0964 \u0986\u09aa\u09a8\u09be\u09b0 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09b0 \u099c\u09a8\u09cd\u09af "
        "\u0995\u09cb\u09a8 package \u09b8\u09ac\u099a\u09c7\u09af\u09bc\u09c7 best, \u09b8\u09c7\u099f\u09be \u09a6\u09c7\u0996\u09be\u09a4\u09c7 \u099a\u09be\u0987\u09b2\u09c7 \u09b0\u09bf\u09aa\u09cd\u09b2\u09be\u0987 \u09a6\u09bf\u09a8 \ud83d\ude4c"
    ),
    3: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09ae\u09a4\u09cb \u0985\u09a8\u09c7\u0995\u09c7\u0987 প্রথমে ভেবে নেন, তারপর এগোন\u0964 "
        "\u09af\u09a6\u09bf \u09b8\u09bf\u09a6\u09cd\u09a7\u09be\u09a8\u09cd\u09a4 \u09a8\u09bf\u09a4\u09c7 \u09b0\u09c7\u09a1\u09bf \u09a5\u09be\u0995\u09c7\u09a8 \u09a4\u09be\u09b9\u09b2\u09c7 \u098f\u0987 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7 "
        "\u09b0\u09c7\u099c\u09bf\u09b8\u09cd\u099f\u09cd\u09b0\u09c7\u09b6\u09a8 \u0995\u09b0\u09c1\u09a8 \u2014 \u09ac\u09be\u09dc\u09a4\u09bf 1 \u09ae\u09be\u09b8 free \u09aa\u09be\u09ac\u09c7\u09a8\u0964"
    ),
    7: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09be\u09a5\u09c7 \u0986\u09b2\u09cb\u099a\u09a8\u09be \u0995\u09b0\u09c7 \u09b8\u09a4\u09cd\u09af\u09bf\u0995\u09be\u09b0\u09c7\u09b0 \u0995\u09cb\u09a8\u09cb "
        "\u099a\u09bf\u09a8\u09cd\u09a4\u09be \u09b0\u09af\u09bc\u09c7\u099b\u09c7 \u09ac\u09b2\u09c1\u09a8? \u09aa\u09cd\u09b0\u09be\u0987\u09b8, \u09ab\u09bf\u099a\u09be\u09b0, \u09ac\u09be \u09b8\u09ae\u09af\u09bc \u09af\u09be\u0987 \u09b9\u09cb\u0995 "
        "\u2014 \u0986\u09ae\u09bf \u09b8\u09ae\u09be\u09a7\u09be\u09a8 \u09a6\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09b0\u09cb \ud83d\ude0a"
    ),
    15: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b6\u09c7\u09b7\u09ac\u09be\u09b0 \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u0995\u09b0\u09b0\u09be\u09ae \u2014 \u09b8\u09be\u0987\u099f \u09ac\u09be\u09a8\u09be\u09a4\u09c7 \u09a4\u09be\u09b9\u09b2\u09c7 "
        "\u098f\u0996\u09a8\u0987 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u0964 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 team \u09b8\u09be\u09a5\u09c7 \u09a5\u09c7\u0995\u09c7 \u09b8\u09ac \u09b9\u09a8\u09cd\u09a1\u09b2 \u0995\u09b0\u09c7 \u09a6\u09bf\u09ac\u09cb\u0964"
    ),
}

DAY_SEQUENCE_POST_DEMO: dict[int, str] = {
    0: (
        "\u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09be\u09b0 \u09b8\u09c1\u09af\u09cb\u0997 \u09a6\u09bf\u09b2\u09be\u09ae \u2014 \u0995\u09c7\u09ae\u09a8 \u09b2\u09be\u0997\u09b2\u09cb? "
        "\u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8 \u09a5\u09be\u0995\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8, \u0986\u09ae\u09bf \u09b8\u09be\u09a5\u09c7\u0987 \u0986\u099b\u09bf \ud83d\ude0a"
    ),
    1: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09c7 \u0995\u09cb\u09a8\u09cb \u09ac\u09bf\u09b7\u09af\u09bc \u09ad\u09be\u09b2\u09cb \u09b2\u09be\u0997\u09b2\u09cb, \u0995\u09cb\u09a8\u099f\u09be \u09a8\u09bf\u09af\u09bc\u09c7 \u09b8\u09a8\u09cd\u09a6\u09c7\u09b9 \u0986\u099b\u09c7? "
        "\u09b8\u09be\u0987\u099f \u09b2\u09be\u0987\u09ad \u0995\u09b0\u09a4\u09c7 \u09aa\u09cd\u09b0\u09af\u09bc\u09cb\u099c\u09a8\u09c0\u09af\u09bc \u09b8\u09ac\u09a4\u09be \u09a8\u09bf\u09af\u09bc\u09c7 \u0986\u09b2\u09cb\u099a\u09a8\u09be \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u0964"
    ),
    3: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09be\u09a8\u09cb\u09b0 \u09aa\u09b0\u09c7 \u0985\u09a8\u09c7\u0995\u09c7\u0987 \u09ac\u09b2\u09c7\u09a8 '\u098f\u0995\u099f\u09c1 \u09ad\u09c7\u09ac\u09c7 \u09a6\u09c7\u0996\u09bf'\u0964 "
        "\u09af\u09a6\u09bf \u09b8\u09bf\u09a6\u09cd\u09a7\u09be\u09a8\u09cd\u09a4 \u09a8\u09c7\u0993\u09af\u09bc\u09be\u09b0 \u09ae\u09a4\u09cb \u09b9\u09af\u09bc\u09c7 \u09a5\u09be\u0995\u09c7\u09a8 \u09a4\u09be\u09b9\u09b2\u09c7 "
        "\u09b0\u09c7\u099c\u09bf\u09b8\u09cd\u099f\u09cd\u09b0\u09c7\u09b6\u09a8 \u0995\u09b0\u09c1\u09a8 \u2014 \u0986\u09ae\u09b0\u09be \u09b8\u09ac \u09b8\u09c7\u099f\u0986\u09aa \u0995\u09b0\u09c7 \u09a6\u09bf\u09ac\u09cb\u0964"
    ),
    7: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09be\u09a8\u09cb\u09b0 \u098f\u0995 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9 \u09aa\u09b0\u09c7 \u09ab\u09cb\u09a8 \u0995\u09b0\u099b\u09bf\u0964 "
        "\u0986\u09aa\u09a8\u09be\u09b0 \u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09c7 \u0995\u09c0 \u0995\u09c0 \u09ab\u09bf\u099a\u09be\u09b0 \u09ad\u09be\u09b2\u09cb \u09b2\u09be\u0997\u09b2\u09cb? "
        "\u098f\u0987 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7 \u09b0\u09c7\u099c\u09bf\u09b8\u09cd\u099f\u09cd\u09b0\u09c7\u09b6\u09a8 \u0995\u09b0\u09b2\u09c7 \u09ac\u09be\u09dc\u09a4\u09bf \u09b8\u09c1\u09ac\u09bf\u09a7\u09be \u09aa\u09be\u09ac\u09c7\u09a8\u0964"
    ),
    15: (
        "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b6\u09c7\u09b7\u09ac\u09be\u09b0 \u099c\u09bf\u099c\u09cd\u099e\u09c7\u09b8 \u0995\u09b0\u09b0\u09be\u09ae \u2014 \u09a1\u09c7\u09ae\u09cb \u09a6\u09c7\u0996\u09c7 "
        "\u0995\u09bf \u09b8\u09bf\u09a6\u09cd\u09a7\u09be\u09a8\u09cd\u09a4 \u09a8\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09b2\u09c7\u09a8 \u09a8\u09be? \u0986\u09b0\u09cb \u0995\u09cb\u09a8\u09cb \u09a4\u09a5\u09cd\u09af \u09a6\u09b0\u0995\u09be\u09b0 "
        "\u09b9\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8, \u0986\u09ae\u09bf \u09aa\u09cd\u09b0\u09b8\u09cd\u09a4\u09c1\u09a4 \ud83d\ude0a"
    ),
}


def get_day_sequence_message(lead_type: str, day: int) -> str:
    """
    #15 — Return the day-based follow-up message for a lead type.
    lead_type: 'new', 'warm', 'post_demo'
    day: 0, 1, 3, 7, 15
    """
    sequences = {
        "new": DAY_SEQUENCE_NEW_LEAD,
        "warm": DAY_SEQUENCE_WARM_LEAD,
        "post_demo": DAY_SEQUENCE_POST_DEMO,
    }
    seq = sequences.get(lead_type, DAY_SEQUENCE_NEW_LEAD)
    closest = min(seq.keys(), key=lambda d: abs(d - day))
    return seq[closest]


# ---------------------------------------------------------------------------
# #36  Follow-up by Buyer Type
# ---------------------------------------------------------------------------

BUYER_TYPE_FOLLOWUP: dict[str, dict] = {
    "new_entrepreneur": {
        "label": "New entrepreneur (first online store)",
        "day_1": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09aa\u09cd\u09b0\u09a5\u09ae\u09ac\u09be\u09b0 \u0985\u09a8\u09b2\u09be\u0987\u09a8 \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09be\u09a8 \u09b8\u09be\u09b9\u09b8\u09c7\u09b0 \u0995\u09be\u099c\u0964 "
            "\u0986\u09ae\u09b0\u09be \u09b6\u09c1\u09b0\u09c1 \u09a5\u09c7\u0995\u09c7 \u09b6\u09c7\u09b7 \u09aa\u09b0\u09cd\u09af\u09a8\u09cd\u09a4 \u09a6\u09bf\u0995\u09a8\u09bf\u09b0\u09cd\u09a6\u09c7\u09b6\u09a8\u09be \u09a6\u09bf\u09af\u09bc\u09c7 \u09a5\u09be\u0995\u09bf\u0964"
        ),
        "day_3": (
            "\u09ac\u09cd\u09af\u09ac\u09b8\u09be \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09a4\u09c7 \u09a6\u09c7\u09b0\u09bf\u09a4\u09c7 \u09b9\u09af\u09bc\u09c7 \u09af\u09be\u099a\u09cd\u099b\u09c7 \u09ad\u09be\u09ac\u09b2\u09c7 \u0986\u099c\u0987 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09c1\u09a8\u0964 "
            "\u09b8\u09be\u0987\u099f \u09ac\u09be\u09a8\u09be\u09a8\u09cb \u09a5\u09c7\u0995\u09c7 \u09aa\u09cd\u09b0\u09a5\u09ae \u09ad\u09bf\u099c\u09bf\u099f\u09b0 \u09aa\u09be\u0993\u09af\u09bc\u09be \u09aa\u09b0\u09cd\u09af\u09a8\u09cd\u09a4 \u0986\u09ae\u09b0\u09be \u09aa\u09be\u09b6\u09c7 \u09a5\u09be\u0995\u09bf\u0964"
        ),
        "objection_hint": "price",
        "proof_type": "success_story",
    },
    "facebook_seller": {
        "label": "Facebook-only seller moving to website",
        "day_1": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, Facebook-\u09a8\u09bf\u09b0\u09cd\u09ad\u09b0 \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09af\u09bc \u09b0\u09bf\u09b8\u09cd\u0995 \u0986\u099b\u09c7 \u2014 \u09a4\u09be\u09b0 \u09b8\u09ae\u09be\u09a7\u09be\u09a8 \u09b9\u09b2\u09cb "
            "\u09a8\u09bf\u099c\u09c7\u09b0 \u09b8\u09be\u0987\u099f \u09b0\u09be\u0996\u09be\u0964 \u09b2\u09cb\u0997\u09cb \u09b0\u09be\u0996\u09c1\u09a8, \u09ac\u09cd\u09b0\u09cd\u09af\u09be\u09a8\u09cd\u09a1 \u09ac\u09be\u09a8\u09be\u09a8\u0964 Facebook \u09ac\u09c1\u09b8\u09cd\u099f\u09c7\u09b0 "
            "ROI-\u0993 \u09b8\u09be\u0987\u099f\u09c7 \u098f\u09b2\u09c7 \u09ac\u09be\u09dc\u09c7\u0964"
        ),
        "day_3": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09ab\u09c7\u09b8\u09ac\u09c1\u0995 \u099a\u09be\u09b2\u09be\u09a4\u09c7 \u09a5\u09be\u0995\u09c1\u09a8, \u09b8\u09be\u09a5\u09c7 eBitans \u09b8\u09be\u0987\u099f \u09af\u09cb\u0997 \u0995\u09b0\u09c1\u09a8\u0964 "
            "\u09a6\u09c1\u099f\u09cb \u09ae\u09bf\u09b2\u09bf\u09af\u09bc\u09c7 \u09ac\u09bf\u0995\u09cd\u09b0\u09af\u09bc \u09a6\u09cd\u09ac\u09bf\u0997\u09c1\u09a3 \u09b9\u09af\u09bc\u09c7 \u09af\u09be\u09af\u09bc\u0964"
        ),
        "objection_hint": "trust",
        "proof_type": "authority_signal",
    },
    "existing_business": {
        "label": "Existing offline business going online",
        "day_1": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09be\u09b0 \u0985\u09ab\u09b2\u09be\u0987\u09a8 \u09ac\u09cd\u09af\u09ac\u09b8\u09be \u0985\u09a8\u09b2\u09be\u0987\u09a8\u09c7 \u09a8\u09bf\u09af\u09bc\u09c7 \u0997\u09c7\u09b2\u09c7 "
            "24/7 \u09ac\u09bf\u0995\u09cd\u09b0\u09af\u09bc \u09b9\u09af\u09bc\u0964 \u0995\u09cb\u09a8\u09cb \u09b8\u09be\u09b2\u09c7\u09b8\u09ae\u09cd\u09af\u09be\u09a8 \u09b2\u09be\u0997\u09c7 \u09a8\u09be, "
            "\u0985\u09b0\u09cd\u09a1\u09be\u09b0 \u0986\u09b8\u09c7 \u0986\u09aa\u09a8\u09be-\u0986\u09aa\u09a8\u09bf\u0964"
        ),
        "day_3": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0985\u09ab\u09b2\u09be\u0987\u09a8 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u0993 \u09a0\u09bf\u0995 \u0986\u099b\u09c7, \u09b8\u09be\u09a5\u09c7 \u0993\u09af\u09bc\u09c7\u09ac\u09b8\u09be\u0987\u099f \u09af\u09cb\u0997 \u0995\u09b0\u09c1\u09a8\u0964 "
            "\u09a6\u09cb\u0995\u09be\u09a8\u09c7\u09b0 \u09aa\u09be\u09b6\u09be\u09aa\u09be\u09b6\u09bf \u0985\u09a8\u09b2\u09be\u0987\u09a8 \u09b9\u09b2\u09c7 \u09ac\u09bf\u0995\u09cd\u09b0\u09af\u09bc \u09ac\u09be\u09dc\u09c7\u0964"
        ),
        "objection_hint": "delay",
        "proof_type": "roi_calculator",
    },
    "competitor_migration": {
        "label": "Migrating from Shopify / WooCommerce / Wix",
        "day_1": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09bf \u0986\u0997\u09c7 \u09af\u09c7 \u09aa\u09cd\u09b2\u09cd\u09af\u09be\u099f\u09ab\u09b0\u09cd\u09ae \u09ac\u09cd\u09af\u09ac\u09b9\u09be\u09b0 \u0995\u09b0\u09a4\u09c7\u09a8 "
            "\u09b8\u09c7\u09b0 \u09a4\u09c1\u09b2\u09a8\u09be\u09af\u09bc eBitans \u09ac\u09be\u0982\u09b2\u09be\u09a6\u09c7\u09b6\u09bf \u09ac\u09be\u099c\u09be\u09b0\u09c7\u09b0 \u099c\u09a8\u09cd\u09af \u09ac\u09c7\u09b6\u09bf "
            "\u0985\u09aa\u09cd\u099f\u09bf\u09ae\u09be\u0987\u099c\u09a1 \u2014 \u09aa\u09c7\u09ae\u09c7\u09a8\u09cd\u099f, \u0995\u09c1\u09b0\u09bf\u09af\u09bc\u09be\u09b0, SMS \u09b8\u09ac \u09b8\u09be\u09a5\u09c7 \u09b2\u09cb\u0995\u09be\u09b2 \u0987\u09a8\u09cd\u099f\u09bf\u0997\u09cd\u09b0\u09c7\u09b6\u09a8\u0964"
        ),
        "day_3": (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09ae\u09be\u0987\u0997\u09cd\u09b0\u09c7\u09b6\u09a8\u09c7 \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u09a6\u09b0\u0995\u09be\u09b0 \u09b9\u09b2\u09c7 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 team \u09b8\u09ae\u09cd\u09aa\u09c2\u09b0\u09cd\u09a3 \u09aa\u09cd\u09b0\u09a1\u09be\u0995\u09cd\u099f "
            "\u09ae\u09be\u0987\u0997\u09cd\u09b0\u09c7\u09b6\u09a8\u09c7 \u09b8\u09be\u09b9\u09be\u09af\u09cd\u09af \u0995\u09b0\u09c7\u0964 \u09a8\u09a4\u09c1\u09a8 \u09b8\u09be\u0987\u099f \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09be\u09b0 "
            "\u099d\u09be\u09ae\u09c7\u09b2\u09be \u0986\u09ae\u09be\u09a6\u09c7\u09b0\u0964"
        ),
        "objection_hint": "trust",
        "proof_type": "competitor_counter",
    },
}


def get_buyer_type_followup(buyer_type: str, day: int) -> str:
    """
    #36 — Return buyer-type-specific follow-up message for a given day.
    buyer_type: 'new_entrepreneur', 'facebook_seller', 'existing_business', 'competitor_migration'
    day: 1 or 3
    """
    data = BUYER_TYPE_FOLLOWUP.get(buyer_type, BUYER_TYPE_FOLLOWUP["new_entrepreneur"])
    key = "day_1" if day <= 1 else "day_3"
    return data.get(key, "")


def detect_buyer_type_from_memory(memory: dict) -> str:
    """Infer buyer type from lead memory fields."""
    selling_method = (memory.get("selling_method") or "").lower()
    business_path = (memory.get("business_path") or "").lower()
    competitor = (memory.get("competitor_mentioned") or "").lower()

    if competitor in ("shopify", "woocommerce", "wix", "wordpress"):
        return "competitor_migration"
    if "facebook" in selling_method or "fb" in selling_method:
        return "facebook_seller"
    if business_path == "existing":
        return "existing_business"
    return "new_entrepreneur"


# ---------------------------------------------------------------------------
# #22  Lost Lead Rescue Flow — price / trust / silent
# ---------------------------------------------------------------------------

LOST_LEAD_RESCUE: dict[str, list] = {
    "price": [
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09bf \u09b9\u09af\u09bc\u09a4\u09cb \u09ad\u09be\u09ac\u099b\u09c7\u09a8 \u09ac\u09be\u099c\u09c7\u099f\u099f\u09be \u09ac\u09c7\u09b6\u09bf\u0964 \u0995\u09bf\u09a8\u09cd\u09a4\u09c1 "
            "\u09ae\u09be\u09b8\u09bf\u0995 \u09ae\u09be\u09a4\u09cd\u09b0 \u09ed\u09ef\u09f3/\u09ae\u09be\u09b8\u09c7 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09c7 \u09a8\u09bf\u099c\u09c7\u09b0 \u09b8\u09be\u0987\u099f \u09b0\u09be\u0996\u09a4\u09c7 \u09aa\u09be\u09b0\u09c7\u09a8\u0964 "
            "\u09aa\u09cd\u09b0\u09a5\u09ae 3 \u09ae\u09be\u09b8 \u09ac\u09cd\u09af\u09be\u09ac\u09b9\u09be\u09b0 \u0995\u09b0\u09c1\u09a8, \u09ac\u09bf\u0995\u09cd\u09b0\u09af\u09bc \u09b6\u09c1\u09b0\u09c1 \u09b9\u09b2\u09c7 \u09a6\u09c7\u0996\u09ac\u09c7\u09a8 ROI "
            "\u0995\u09a4\u099f\u09be \u09ad\u09be\u09b2\u09cb\u0964"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b6\u09c1\u09a7\u09c1 price-\u098f\u09b0 \u0995\u09be\u09b0\u09a3\u09c7 \u09af\u09a6\u09bf \u0986\u099f\u0995\u09c7 \u09a5\u09be\u0995\u09c7\u09a8 \u09a4\u09be\u09b9\u09b2\u09c7 "
            "\u098f\u0995\u099f\u09be \u0995\u09a5\u09be \u09a8\u09bf\u09a8 \u2014 \u09b6\u09c1\u09b0\u09c1\u09a4\u09c7 \u099b\u09cb\u099f \u09aa\u09cd\u09af\u09be\u0995\u09c7\u099c\u09c7 \u09b6\u09c1\u09b0\u09c1 \u0995\u09b0\u09c1\u09a8, "
            "\u09ac\u09cd\u09af\u09ac\u09b8\u09be \u09ac\u09be\u09dc\u09b2\u09c7 \u0986\u09aa\u0997\u09cd\u09b0\u09c7\u09a1 \u0995\u09b0\u09c1\u09a8\u0964 Risk \u09b6\u09c2\u09a8\u09cd\u09af!"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b6\u09c7\u09b7 \u0985\u09ab\u09be\u09b0 \u2014 \u098f\u0987 \u09b8\u09aa\u09cd\u09a4\u09be\u09b9\u09c7 \u09b0\u09c7\u099c\u09bf\u09b8\u09cd\u099f\u09cd\u09b0\u09c7\u09b6\u09a8 \u0995\u09b0\u09b2\u09c7 "
            "1 \u09ae\u09be\u09b8 \u09ac\u09be\u09dc\u09a4\u09bf \u09ab\u09cd\u09b0\u09bf \u09a6\u09bf\u09af\u09bc\u09c7 \u09a6\u09bf\u099a\u09cd\u099b\u09bf\u0964 \u09b8\u09c1\u09af\u09cb\u0997\u099f\u09be \u09b9\u09be\u09a4\u099b\u09be\u09dc\u09be \u0995\u09b0\u09ac\u09c7\u09a8 \u09a8\u09be \u09b2\u09be\u09ad\u099c\u09a8\u0995 \ud83d\ude0a"
        ),
    ],
    "trust": [
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09ac\u09bf\u09b6\u09cd\u09ac\u09be\u09b8 \u09a8\u09bf\u09af\u09bc\u09c7 \u09b8\u09a8\u09cd\u09a6\u09c7\u09b9 \u09a5\u09be\u0995\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8\u0964 "
            "eBitans \u098f\u09b0 \u0985\u09a7\u09c0\u09a8\u09c7 1200+ \u09b8\u09be\u0987\u099f \u09b2\u09be\u0987\u09ad \u0986\u099b\u09c7\u0964 "
            "\u09ac\u09be\u0982\u09b2\u09be\u09a6\u09c7\u09b6 ICT Ministry-\u09b0 \u0985\u09a8\u09c1\u09ae\u09cb\u09a6\u09bf\u09a4 \u09a8\u09b2\u09c7\u099c \u09aa\u09be\u09b0\u09cd\u099f\u09a8\u09be\u09b0\u0964 "
            "\u0986\u09aa\u09a8\u09bf \u099a\u09be\u0987\u09b2\u09c7 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 \u0985\u09ab\u09bf\u09b8\u09c7 \u098f\u09b8\u09c7 \u09a6\u09c7\u0996\u09a4\u09c7 \u09aa\u09be\u09b0\u09c7\u09a8\u0964"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b8\u09a4\u09bf\u09a8\u09cd\u09b8\u09be\u09b0\u09c7 \u09ac\u09b2\u09a4\u09c7 \u0997\u09c7\u09b2\u09c7 \u0986\u09ae\u09be\u09a6\u09c7\u09b0 \u09b8\u09be\u09b0\u09cd\u09ad\u09bf\u09b8\u09c7 \u09ad\u09b0\u09b8\u09be \u09a8\u09be "
            "\u09b0\u09be\u0996\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8\u0964 3 \u099c\u09a8 \u09ac\u09be\u09b8\u09cd\u09a4\u09ac \u0997\u09cd\u09b0\u09be\u09b9\u0995\u09c7\u09b0 \u09a8\u09be\u09ae, \u09a8\u09ae\u09cd\u09ac\u09b0 "
            "\u09a6\u09bf\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf \u09af\u09be\u0981\u09b0\u09be এখন eBitans ব্যবহার করছেন \u2014 \u09a4\u09be\u09a6\u09c7\u09b0 \u09b8\u09be\u09a5\u09c7 "
            "\u09b8\u09b0\u09be\u09b8\u09b0\u09bf \u0995\u09a5\u09be \u09ac\u09b2\u09a4\u09c7 \u09aa\u09be\u09b0\u09ac\u09c7\u09a8\u0964"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b8\u09c7\u09ac\u09be \u09ad\u09be\u09b2\u09cb \u09b9\u09af\u09bc\u09c7\u099b\u09c7 \u09a8\u09be \u09ae\u09a8\u09c7 \u09b9\u09b2\u09c7 \u09ac\u09b2\u09c1\u09a8 \u2014 \u098f\u0995\u09c1\u09b6\u09c7 \u09ae\u09be\u09a8\u09bf\u09ac\u09cd\u09af\u09be\u0995 \u0997\u09cd\u09af\u09be\u09b0\u09be\u09a8\u09cd\u099f\u09bf \u09a6\u09bf\u09af\u09bc\u09c7 \u09a5\u09be\u0995\u09bf\u0964"
        ),
    ],
    "silent": [
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u0986\u09aa\u09a8\u09bf \u09ac\u09cd\u09af\u09b8\u09cd\u09a4 \u09a5\u09be\u0995\u09a4\u09c7 \u09aa\u09be\u09b0\u09c7\u09a8, \u09ac\u09c1\u099d\u09a4\u09c7 \u09aa\u09be\u09b0\u099b\u09bf\u0964 "
            "\u09af\u0996\u09a8 \u09b8\u09c1\u09af\u09cb\u0997 \u09aa\u09be\u09ac\u09c7\u09a8 reply \u09a6\u09bf\u09a8 \u2014 \u0986\u09ae\u09bf \u098f\u0996\u09be\u09a8\u09c7\u0987 \u0986\u099b\u09bf \ud83d\ude0a"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u098f\u0995\u099f\u09be \u09b6\u09c1\u09a7\u09c1 \u09b9\u09cd\u09af\u09be\u0981 \u09ac\u09be \u09a8\u09be \u09a6\u09bf\u09af\u09bc\u09c7 \u09a6\u09bf\u09a8 \u2014 "
            "\u0986\u09aa\u09a8\u09be\u09b0 \u09ac\u09cd\u09af\u09ac\u09b8\u09be\u09b0 \u099c\u09a8\u09cd\u09af \u09b8\u09ac\u099a\u09c7\u09af\u09bc\u09c7 \u09b8\u09b9\u099c \u0989\u09aa\u09be\u09af\u09bc\u09c7 \u0985\u09a8\u09b2\u09be\u0987\u09a8\u09c7 \u0986\u09b8\u09be \u09a6\u09b0\u0995\u09be\u09b0 \u0995\u09bf\u09a8\u09be?"
        ),
        (
            "\u09ad\u09be\u0987\u099c\u09be\u09a8, \u09b6\u09c7\u09b7 \u09ab\u09cb\u09a8 \u2014 \u09b8\u09a4\u09cd\u09af\u09bf\u0995\u09be\u09b0\u09c7\u09b0 \u0995\u09cb\u09a8\u09cb \u09aa\u09cd\u09b0\u09b6\u09cd\u09a8 \u09ac\u09be \u09aa\u09cd\u09b0\u09a4\u09bf\u09ac\u09a8\u09cd\u09a7\u0995 \u09a5\u09be\u0995\u09b2\u09c7 "
            "\u09ac\u09b2\u09c1\u09a8\u0964 \u0986\u09ae\u09b0\u09be \u09b8\u09ae\u09be\u09a7\u09be\u09a8 \u0995\u09b0\u09a4\u09c7 \u09aa\u09be\u09b0\u09bf\u0964"
        ),
    ],
}


def get_lost_lead_rescue_message(rescue_type: str, session_id: str = "", attempt: int = 1) -> str:
    """
    #22 — Return a lost lead rescue message.
    rescue_type: 'price', 'trust', 'silent'
    attempt: 1, 2, or 3 (cycles through variants)
    """
    variants = LOST_LEAD_RESCUE.get(rescue_type, LOST_LEAD_RESCUE["silent"])
    idx = (attempt - 1) % len(variants)
    return variants[idx]


def classify_lost_lead_type(memory: dict, history: list | None = None) -> str:
    """
    #22 — Detect why a lead went silent/lost.
    Returns 'price', 'trust', or 'silent'.
    """
    last_objection = (memory.get("last_objection") or "").lower()
    stage = (memory.get("sales_stage") or "").lower()

    price_signals = ("price", "dam", "boro", "beshi", "costly", "expensive", "bajete")
    trust_signals = ("trust", "scam", "real", "fake", "bishas", "proof", "sure")

    if any(s in last_objection for s in price_signals):
        return "price"
    if any(s in last_objection for s in trust_signals):
        return "trust"

    if history:
        last_few = " ".join(
            (m.get("content") or "") for m in (history[-5:] if len(history) > 5 else history)
            if m.get("role") == "user"
        ).lower()
        if any(s in last_few for s in price_signals):
            return "price"
        if any(s in last_few for s in trust_signals):
            return "trust"

    return "silent"


# ---------------------------------------------------------------------------
# #19  Handoff Outcome Classification
# ---------------------------------------------------------------------------

HANDOFF_OUTCOMES = {
    "payment_confirmed": {
        "label": "Payment confirmed",
        "next_action": "onboarding",
        "followup_reason": None,
    },
    "payment_pending": {
        "label": "Payment promised but not confirmed",
        "next_action": "payment_followup",
        "followup_reason": "payment_promise",
    },
    "human_takeover": {
        "label": "Handed off to human agent",
        "next_action": "monitor",
        "followup_reason": "call_back_later",
    },
    "demo_requested": {
        "label": "Demo requested / sent",
        "next_action": "demo_followup",
        "followup_reason": "demo_pending",
    },
    "office_visit_promised": {
        "label": "Customer promised office visit",
        "next_action": "office_followup",
        "followup_reason": "will_visit_office",
    },
    "thinking": {
        "label": "Customer said will think / decide later",
        "next_action": "warm_followup",
        "followup_reason": "janabo",
    },
    "lost_price": {
        "label": "Lost — price objection",
        "next_action": "rescue_price",
        "followup_reason": "price_sensitive_followup",
    },
    "lost_trust": {
        "label": "Lost — trust issue",
        "next_action": "rescue_trust",
        "followup_reason": "scenario_followup",
    },
    "lost_silent": {
        "label": "Lost — went silent",
        "next_action": "rescue_silent",
        "followup_reason": "stopped_replying",
    },
    "not_qualified": {
        "label": "Not qualified / wrong fit",
        "next_action": "close",
        "followup_reason": None,
    },
}


def classify_handoff_outcome(memory: dict, history: list | None = None) -> str:
    """
    #19 — Classify what happened at the end of a conversation.
    Returns one of the HANDOFF_OUTCOMES keys.
    """
    stage = (memory.get("sales_stage") or "").lower()
    conversion = (memory.get("conversion_status") or "").lower()
    win_loss = (memory.get("win_loss_classification") or "").lower()
    last_objection = (memory.get("last_objection") or "").lower()

    if conversion in ("converted", "paid", "registered"):
        return "payment_confirmed"
    if conversion in ("payment_promised", "pending_payment"):
        return "payment_pending"
    if stage in ("handoff", "human"):
        return "human_takeover"
    if stage == "demo_sent":
        return "demo_requested"
    if "visit" in stage or "office" in last_objection:
        return "office_visit_promised"
    if win_loss == "lost_price" or "price" in last_objection:
        return "lost_price"
    if win_loss == "lost_trust" or "trust" in last_objection:
        return "lost_trust"
    if win_loss in ("lost", "lost_silent") or stage in ("cold", "inactive"):
        return "lost_silent"
    if stage in ("exploring", "qualified") and not conversion:
        return "thinking"
    if stage in ("unqualified", "wrong_fit"):
        return "not_qualified"

    return "thinking"


def get_handoff_outcome_hint(memory: dict, history: list | None = None) -> str:
    """Return a hint block describing the handoff outcome for the LLM."""
    outcome_key = classify_handoff_outcome(memory, history)
    outcome = HANDOFF_OUTCOMES.get(outcome_key, {})
    if not outcome:
        return ""
    lines = [
        "[INTERNAL HINT — never show to customer]",
        f"Handoff outcome: {outcome['label']}",
        f"Recommended next action: {outcome['next_action']}",
    ]
    if outcome.get("followup_reason"):
        lines.append(f"Auto-queue follow-up reason: {outcome['followup_reason']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# #20  Auto-escalation / Back-to-bot Detection
# ---------------------------------------------------------------------------

_ESCALATION_TRIGGERS = (
    # human handoff requests
    "\u09ae\u09be\u09a8\u09c1\u09b7\u09c7\u09b0 \u09b8\u09be\u09a5\u09c7 \u0995\u09a5\u09be",
    "human agent",
    "real person",
    "\u0986\u09b8\u09b2 \u0995\u09be\u09b0\u09cb",
    "\u09b8\u09b0\u09be\u09b8\u09b0\u09bf \u0995\u09a5\u09be",
    "\u09ae\u09cd\u09af\u09be\u09a8\u09c7\u099c\u09be\u09b0",
    "manager",
    "supervisor",
    "\u09ac\u09b8",
    "\u0985\u09ab\u09bf\u09b8 \u09a5\u09c7\u0995\u09c7",
)

_BACK_TO_BOT_TRIGGERS = (
    "ok tell me more",
    "\u09a0\u09bf\u0995 \u0986\u099b\u09c7",
    "\u09ac\u09c1\u099d\u09b2\u09be\u09ae",
    "\u099c\u09be\u09a8\u09be\u09a8",
    "\u09ac\u09b2\u09c1\u09a8",
    "\u09a4\u09be\u09b9\u09b2\u09c7",
    "continue",
    "\u09b9\u09cd\u09af\u09be\u0981",
    "yes",
    "ok",
)


def detect_escalation_request(user_text: str) -> bool:
    """#20 — True when user wants to speak with a human agent."""
    t = (user_text or "").lower()
    return any(trigger.lower() in t for trigger in _ESCALATION_TRIGGERS)


def detect_back_to_bot(user_text: str, memory: dict) -> bool:
    """
    #20 — True when a previously-escalated conversation can return to bot.
    Only relevant when memory['sales_stage'] == 'handoff'.
    """
    if (memory.get("sales_stage") or "").lower() != "handoff":
        return False
    t = (user_text or "").lower()
    return any(trigger.lower() in t for trigger in _BACK_TO_BOT_TRIGGERS)


def build_escalation_hint(user_text: str, memory: dict) -> str:
    """#20 — Returns hint block for escalation / back-to-bot handling."""
    if detect_escalation_request(user_text):
        return (
            "[INTERNAL HINT — never show to customer]\n"
            "Customer is requesting to speak with a human agent. "
            "Acknowledge warmly, offer to connect them with the team, and share contact: 01886515578. "
            "Do NOT keep pitching — just facilitate the handoff."
        )
    if detect_back_to_bot(user_text, memory):
        return (
            "[INTERNAL HINT — never show to customer]\n"
            "Previously escalated conversation — customer is re-engaging. "
            "Welcome them back, briefly recap where we left off, and continue the sales flow."
        )
    return ""


# ---------------------------------------------------------------------------
# #39  Sales Analytics Action Loop
# ---------------------------------------------------------------------------

def build_analytics_action_hint(memory: dict) -> str:
    """
    #39 — Provide the LLM with a brief analytics-driven action recommendation
    based on current lead score, stage, and objection type.
    """
    score = int(memory.get("lead_score") or 0)
    stage = (memory.get("sales_stage") or "").lower()
    objection = (memory.get("last_objection") or "").lower()
    temperature = (memory.get("lead_temperature") or "").lower()

    actions = []

    if score >= 70 and stage not in ("converted", "closed"):
        actions.append("High score lead — push for close: use urgency or offer close this turn.")

    if score < 30 and stage not in ("cold", "inactive"):
        actions.append("Low engagement — switch to discovery mode, ask 1 open question.")

    if objection == "price":
        actions.append("Price objection active — use installment framing or ROI calculation.")

    if objection == "trust":
        actions.append("Trust objection active — inject authority signal or real customer proof.")

    if objection == "delay":
        actions.append("Delay objection — add urgency (offer expiry, limited slots, seasonal).")

    if temperature == "cold" and stage in ("exploring", "qualified"):
        actions.append("Cold lead — use reciprocity hook or value-first content before pitching.")

    if not actions:
        return ""

    lines = ["[INTERNAL ANALYTICS HINT — never show to customer]"]
    lines += [f"- {a}" for a in actions]
    return "\n".join(lines)
