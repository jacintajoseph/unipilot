import datetime
from typing import List, Dict, Any, Optional, Tuple, Set

def distribute_topics_into_tasks(
    topics: List[Dict[str, Any]],
    start_date: datetime.date,
    course_id: Optional[int] = None,
    course_name: str = "",
    exam_date: Optional[datetime.date] = None,
    weekday_limit: float = 3.0,
    weekend_limit: float = 5.0,
    days_off: Optional[Set[datetime.date]] = None,
    existing_daily_hours: Optional[Dict[datetime.date, float]] = None
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Deterministically distributes syllabus topics into daily study tasks.
    
    Rules:
    1. Hard topics scheduled earlier (hard -> medium -> easy).
    2. Respects daily hour limits (weekday vs weekend) and accounts for existing workload.
    3. Never schedules on marked days off.
    4. Never schedules on or after the exam date.
    5. Reserves the last 2-3 days before the exam for revision.
    """
    days_off_set = days_off or set()
    daily_hours = dict(existing_daily_hours or {})

    diff_order = {"hard": 0, "medium": 1, "easy": 2}
    sorted_topics = sorted(topics, key=lambda x: diff_order.get(str(x.get("difficulty", "medium")).lower(), 1))

    revision_days = 2 if exam_date and (exam_date - start_date).days > 5 else 0
    cutoff_date = (exam_date - datetime.timedelta(days=revision_days + 1)) if exam_date else (start_date + datetime.timedelta(days=60))

    if exam_date and cutoff_date < start_date:
        return [], topics, f"Start date ({start_date}) is too close to exam date ({exam_date}) to schedule all topics."

    scheduled_tasks: List[Dict[str, Any]] = []
    unscheduled_topics: List[Dict[str, Any]] = []

    curr_date = start_date
    topic_idx = 0
    total_topics = len(sorted_topics)
    max_date = start_date + datetime.timedelta(days=120)

    while topic_idx < total_topics and curr_date <= cutoff_date and curr_date <= max_date:
        if curr_date in days_off_set:
            curr_date += datetime.timedelta(days=1)
            continue

        day_limit = weekend_limit if curr_date.weekday() >= 5 else weekday_limit
        used_today = daily_hours.get(curr_date, 0.0)
        available_today = max(0.0, day_limit - used_today)

        placed_any = False
        while topic_idx < total_topics:
            topic = sorted_topics[topic_idx]
            duration = float(topic.get("estimated_hours", 1.5))

            if available_today >= duration or (placed_any is False and available_today >= 0.5):
                prefix = f"{course_name} – " if course_name else ""
                unit_label = f"[{topic.get('unit', '')}] " if topic.get("unit") else ""
                title = f"{prefix}{unit_label}{topic.get('topic', 'Study')}"

                task_dict = {
                    "course_id": course_id,
                    "title": title.strip(),
                    "date": curr_date,
                    "duration_hours": duration,
                    "status": "todo",
                    "source": "ai",
                    "topic_ref": topic.get("topic", "")
                }
                scheduled_tasks.append(task_dict)

                daily_hours[curr_date] = used_today + duration
                available_today -= duration
                used_today += duration
                placed_any = True
                topic_idx += 1
            else:
                break

        curr_date += datetime.timedelta(days=1)

    if exam_date and revision_days > 0 and scheduled_tasks:
        rev_date1 = exam_date - datetime.timedelta(days=2)
        rev_date2 = exam_date - datetime.timedelta(days=1)

        if rev_date1 not in days_off_set and rev_date1 >= start_date:
            scheduled_tasks.append({
                "course_id": course_id,
                "title": f"{course_name} – Intensive Revision & Problem Sets",
                "date": rev_date1,
                "duration_hours": 2.0,
                "status": "todo",
                "source": "ai",
                "topic_ref": "Revision"
            })

        if rev_date2 not in days_off_set and rev_date2 >= start_date:
            scheduled_tasks.append({
                "course_id": course_id,
                "title": f"{course_name} – Final Concepts & Cheatsheet Review",
                "date": rev_date2,
                "duration_hours": 1.5,
                "status": "todo",
                "source": "ai",
                "topic_ref": "Final Review"
            })

    while topic_idx < total_topics:
        unscheduled_topics.append(sorted_topics[topic_idx])
        topic_idx += 1

    warning_msg = None
    if unscheduled_topics:
        total_over = sum(t.get("estimated_hours", 1.5) for t in unscheduled_topics)
        warning_msg = (
            f"Could not fit {len(unscheduled_topics)} topics ({total_over:.1f} hours) "
            f"before the exam on {exam_date.strftime('%b %d')}. "
            "Consider increasing daily study hours or dropping lower-priority topics."
        )

    return scheduled_tasks, unscheduled_topics, warning_msg

def reschedule_overdue_tasks(
    overdue_tasks: List[Any],
    upcoming_tasks: List[Any],
    today: datetime.date,
    weekday_limit: float = 3.0,
    weekend_limit: float = 5.0,
    days_off: Optional[Set[datetime.date]] = None,
    exam_dates_by_course: Optional[Dict[int, datetime.date]] = None
) -> Tuple[List[Tuple[int, datetime.date, datetime.date]], List[str]]:
    """
    Reschedules overdue tasks and ripples forward upcoming tasks starting from `today`.
    
    Rules:
    1. Overdue tasks are prioritized and packed starting from today.
    2. Respects daily hour limits and days off.
    3. Checks exam dates: if tasks for a course get pushed on or past the exam date,
       raises a clear warning indicating how many hours exceeded capacity.
       
    Returns:
        (changes_list, warnings_list)
        where changes_list is [(task_id, old_date, new_date)]
    """
    days_off_set = days_off or set()
    exam_dates = exam_dates_by_course or {}

    # Combine overdue tasks + upcoming incomplete tasks
    all_pending = []
    for t in overdue_tasks:
        t_id = t["id"] if isinstance(t, dict) else t.id
        t_title = t["title"] if isinstance(t, dict) else t.title
        t_date = t["date"] if isinstance(t, dict) else t.date
        t_dur = float(t["duration_hours"] if isinstance(t, dict) else (t.duration_hours or 1.0))
        c_id = t["course_id"] if isinstance(t, dict) else t.course_id
        all_pending.append({
            "id": t_id,
            "title": t_title,
            "old_date": t_date,
            "duration": t_dur,
            "course_id": c_id
        })

    for t in upcoming_tasks:
        t_id = t["id"] if isinstance(t, dict) else t.id
        t_title = t["title"] if isinstance(t, dict) else t.title
        t_date = t["date"] if isinstance(t, dict) else t.date
        t_dur = float(t["duration_hours"] if isinstance(t, dict) else (t.duration_hours or 1.0))
        c_id = t["course_id"] if isinstance(t, dict) else t.course_id
        status = t["status"] if isinstance(t, dict) else t.status
        if status == "todo":
            all_pending.append({
                "id": t_id,
                "title": t_title,
                "old_date": t_date,
                "duration": t_dur,
                "course_id": c_id
            })

    changes: List[Tuple[int, datetime.date, datetime.date]] = []
    warnings: List[str] = []

    curr_date = today
    daily_used = 0.0
    task_idx = 0
    total = len(all_pending)

    while task_idx < total and (curr_date - today).days < 120:
        if curr_date in days_off_set:
            curr_date += datetime.timedelta(days=1)
            daily_used = 0.0
            continue

        day_limit = weekend_limit if curr_date.weekday() >= 5 else weekday_limit
        room = max(0.0, day_limit - daily_used)

        placed_any = False
        while task_idx < total:
            item = all_pending[task_idx]
            dur = item["duration"]
            c_id = item["course_id"]

            # Exam boundary check
            exam_d = exam_dates.get(c_id)
            if exam_d and curr_date >= exam_d:
                warnings.append(
                    f"Task '{item['title']}' ({dur:.1f}h) pushed past exam date ({exam_d.strftime('%b %d')}). "
                    "Consider dropping or merging this task."
                )

            if room >= dur or (placed_any is False and room >= 0.5):
                changes.append((item["id"], item["old_date"], curr_date))
                daily_used += dur
                room -= dur
                placed_any = True
                task_idx += 1
            else:
                break

        curr_date += datetime.timedelta(days=1)
        daily_used = 0.0

    return changes, warnings

def shift_all_tasks_by_days(tasks: List[Any], n_days: int) -> List[Tuple[int, datetime.date]]:
    """
    Calculates new dates when shifting all tasks by n_days.
    Returns list of (task_id, new_date).
    """
    updates = []
    delta = datetime.timedelta(days=n_days)
    for t in tasks:
        t_id = t["id"] if isinstance(t, dict) else t.id
        t_date = t["date"] if isinstance(t, dict) else t.date
        new_date = t_date + delta
        updates.append((t_id, new_date))
    return updates

def distribute_multi_course_tasks(
    courses_with_topics: List[Dict[str, Any]],
    start_date: datetime.date,
    deadline_date: datetime.date,
    daily_hours_limit: float = 4.0,
    days_off: Optional[Set[datetime.date]] = None,
    existing_daily_hours: Optional[Dict[datetime.date, float]] = None
) -> List[Dict[str, Any]]:
    """
    Evenly distributes syllabus topics from multiple courses across days leading up to a target deadline.
    Interleaves topics from different courses to ensure balanced study variety.
    
    Returns a list of action dicts:
    [
        {
            "action_type": "add_task",
            "description": "Add 'Python – OOP & Classes' on Dec 01 (2.0h)",
            "params": {"course_name": "Python", "title": "Python – OOP & Classes", "date": "2026-12-01", "duration_hours": 2.0}
        },
        ...
    ]
    """
    days_off_set = days_off or set()
    daily_hours = dict(existing_daily_hours or {})

    if deadline_date < start_date:
        deadline_date = start_date + datetime.timedelta(days=7)

    # Flatten and interleave topics across courses
    # courses_with_topics is: [{"course_name": "Python", "course_id": 1, "topics": [...]}, ...]
    all_queue = []
    max_len = max((len(c.get("topics", [])) for c in courses_with_topics), default=0)

    for i in range(max_len):
        for c in courses_with_topics:
            c_name = c.get("course_name", "")
            c_id = c.get("course_id")
            topics = c.get("topics", [])
            if i < len(topics):
                item = topics[i]
                topic_title = item.get("topic", f"Study Session {i+1}")
                unit = item.get("unit", "")
                dur = float(item.get("estimated_hours", 2.0))
                # Bound duration between 1.0 and 3.0
                dur = max(1.0, min(dur, daily_hours_limit))
                prefix = f"{c_name} – " if c_name else ""
                unit_str = f"[{unit}] " if unit else ""
                all_queue.append({
                    "course_name": c_name,
                    "course_id": c_id,
                    "title": f"{prefix}{unit_str}{topic_title}".strip(),
                    "duration_hours": dur
                })

    if not all_queue:
        # If no topics, create balanced study blocks per course
        for c in courses_with_topics:
            c_name = c.get("course_name", "General")
            c_id = c.get("course_id")
            for block_num in range(1, 4):
                all_queue.append({
                    "course_name": c_name,
                    "course_id": c_id,
                    "title": f"{c_name} – Core Syllabus Block {block_num}",
                    "duration_hours": min(2.0, daily_hours_limit)
                })

    actions = []
    curr_date = start_date
    topic_idx = 0
    total_items = len(all_queue)

    while topic_idx < total_items and curr_date <= deadline_date:
        if curr_date in days_off_set:
            curr_date += datetime.timedelta(days=1)
            continue

        used_today = daily_hours.get(curr_date, 0.0)
        available_today = max(0.0, daily_hours_limit - used_today)

        placed_any = False
        while topic_idx < total_items:
            item = all_queue[topic_idx]
            dur = item["duration_hours"]

            if available_today >= dur or (not placed_any and available_today >= 1.0):
                actual_dur = min(dur, available_today) if available_today >= 1.0 else dur
                actions.append({
                    "action_type": "add_task",
                    "description": f"Add '{item['title']}' on {curr_date.strftime('%b %d')} ({actual_dur:.1f}h)",
                    "params": {
                        "course_name": item["course_name"],
                        "title": item["title"],
                        "date": curr_date.isoformat(),
                        "duration_hours": round(actual_dur, 1)
                    }
                })
                daily_hours[curr_date] = used_today + actual_dur
                available_today -= actual_dur
                used_today += actual_dur
                placed_any = True
                topic_idx += 1
            else:
                break

        curr_date += datetime.timedelta(days=1)

    return actions

