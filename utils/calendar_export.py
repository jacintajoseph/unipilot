import datetime
from typing import List, Dict, Any
from icalendar import Calendar, Event, vText

class CalendarExporter:
    """Exports academic calendar events to RFC 5545 standard .ics format."""

    @staticmethod
    def export_events_to_ics(events: List[Dict[str, Any]], calendar_name: str = "UniPilot Academic Schedule") -> bytes:
        cal = Calendar()
        cal.add("prodid", "-//UniPilot Smart Academic Planner//CHRIST University//EN")
        cal.add("version", "2.0")
        cal.add("x-wr-calname", calendar_name)

        for ev in events:
            e = Event()
            e.add("summary", ev.get("title", "Academic Event"))
            
            start_dt = ev.get("start_datetime")
            end_dt = ev.get("end_datetime")
            if not end_dt:
                end_dt = start_dt + datetime.timedelta(hours=1) if start_dt else datetime.datetime.now()
            if not start_dt:
                start_dt = datetime.datetime.now()

            e.add("dtstart", start_dt)
            e.add("dtend", end_dt)
            e.add("dtstamp", datetime.datetime.utcnow())

            if ev.get("location"):
                e.add("location", vText(ev.get("location")))
            if ev.get("description"):
                e.add("description", vText(ev.get("description")))
            if ev.get("event_type"):
                e.add("categories", [ev.get("event_type")])

            cal.add_component(e)

        return cal.to_ical()
