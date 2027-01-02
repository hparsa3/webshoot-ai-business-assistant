from datetime import datetime, timezone


def escape_text(value: str) -> str:
    return (value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))


def fold_line(value: str) -> str:
    # RFC 5545 limits content lines to 75 octets, including continuation spaces.
    lines = []
    current = ""
    for character in value:
        if len((current + character).encode("utf-8")) > 75:
            lines.append(current)
            current = " "
        current += character
    lines.append(current)
    return "\r\n".join(lines)


def calendar_document(entries, now=None) -> str:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Webshoot Inc.//Booking Calendar//EN", "CALSCALE:GREGORIAN"]
    for project, booking in entries:
        start = booking.starts_at
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        lines.extend(["BEGIN:VEVENT", "UID:" + escape_text(project.id) + "@webshootco.com",
                      "DTSTAMP:" + stamp, "DTSTART:" + start.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                      "SUMMARY:" + escape_text(project.name),
                      "DESCRIPTION:" + escape_text("Webshoot booking · " + booking.timezone_name), "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_line(line) for line in lines) + "\r\n"
