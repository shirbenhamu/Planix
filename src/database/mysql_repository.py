# Repository layer: the only place in Planix that knows SQL.
# It maps between the domain dataclasses (Course, ExamPeriod, ...) and the MySQL tables
# defined in schema.sql. Every write runs inside a single transaction, and every query
# uses parameterized statements (%s placeholders) so user data is never concatenated into SQL.

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from src.database.mysql_connection import MySQLConnectionManager
from src.MVP.models.course import Course, ProgramCourseInfo
from src.MVP.models.exam_period import ExamPeriod, ExcludedDate


class MySQLRepository:
    def __init__(self, connection_manager: Optional[MySQLConnectionManager] = None):
        self.db = connection_manager or MySQLConnectionManager()

    # ------------------------------------------------------------------ courses

    def save_courses(self, courses: Iterable[Course]) -> None:
        """Upserts courses and rewrites each course's program links, atomically."""
        # A later record with the same id wins, like DataManager's in-memory dict
        courses = list({c.course_id: c for c in courses}.values())
        if not courses:
            return
        program_ids = sorted({info.program_id for c in courses for info in c.program_info})
        course_rows = [(c.course_id, c.course_name, c.instructor, c.evaluation_method) for c in courses]
        # (course_id, program_id) is the primary key, so keep one link per pair
        links = {
            (c.course_id, info.program_id): (c.course_id, info.program_id, info.year, info.semester, info.requirement)
            for c in courses for info in c.program_info
        }
        link_rows = list(links.values())

        with self.db.transaction() as cur:
            if program_ids:
                cur.executemany(
                    "INSERT IGNORE INTO programs (program_id) VALUES (%s)",
                    [(pid,) for pid in program_ids],
                )
            cur.executemany(
                "INSERT INTO courses (course_id, course_name, instructor, evaluation_method) "
                "VALUES (%s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE course_name = VALUES(course_name), "
                "instructor = VALUES(instructor), evaluation_method = VALUES(evaluation_method)",
                course_rows,
            )
            cur.executemany(
                "DELETE FROM course_programs WHERE course_id = %s",
                [(c.course_id,) for c in courses],
            )
            if link_rows:
                cur.executemany(
                    "INSERT INTO course_programs (course_id, program_id, year, semester, requirement) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    link_rows,
                )

    def load_courses(self, course_ids: Optional[Sequence[str]] = None) -> List[Course]:
        """Loads courses with their program info in one JOIN query.
        When course_ids is given, only those courses are returned, in that order."""
        sql = (
            "SELECT c.course_id, c.course_name, c.instructor, c.evaluation_method, "
            "       cp.program_id, cp.year, cp.semester, cp.requirement "
            "FROM courses c "
            "LEFT JOIN course_programs cp ON cp.course_id = c.course_id"
        )
        params: Tuple = ()
        if course_ids is not None:
            if not course_ids:
                return []
            sql += " WHERE c.course_id IN (" + ", ".join(["%s"] * len(course_ids)) + ")"
            params = tuple(course_ids)
        sql += " ORDER BY c.course_id, cp.program_id"

        with self.db.transaction() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

        courses: Dict[str, Course] = {}
        for row in rows:
            course = courses.get(row["course_id"])
            if course is None:
                course = Course(
                    course_id=row["course_id"],
                    course_name=row["course_name"],
                    instructor=row["instructor"],
                    evaluation_method=row["evaluation_method"],
                    program_info=[],
                )
                courses[row["course_id"]] = course
            if row["program_id"] is not None:
                course.program_info.append(ProgramCourseInfo(
                    program_id=row["program_id"],
                    year=int(row["year"]),
                    semester=row["semester"],
                    requirement=row["requirement"],
                ))

        if course_ids is not None:
            return [courses[cid] for cid in dict.fromkeys(course_ids) if cid in courses]
        return list(courses.values())

    # ------------------------------------------------------------- exam periods

    def save_exam_periods(self, periods: Iterable[ExamPeriod]) -> None:
        """Upserts each (semester, moed) period and replaces its excluded dates."""
        periods = list(periods)
        if not periods:
            return
        with self.db.transaction() as cur:
            for period in periods:
                # LAST_INSERT_ID(period_id) makes lastrowid return the id on update as well as insert
                cur.execute(
                    "INSERT INTO exam_periods (semester, moed, start_date, end_date) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE start_date = VALUES(start_date), "
                    "end_date = VALUES(end_date), period_id = LAST_INSERT_ID(period_id)",
                    (period.semester, period.moed, period.start_date, period.end_date),
                )
                period_id = cur.lastrowid
                cur.execute("DELETE FROM excluded_dates WHERE period_id = %s", (period_id,))
                if period.excluded_dates:
                    cur.executemany(
                        "INSERT INTO excluded_dates (period_id, start_date, end_date, comment) "
                        "VALUES (%s, %s, %s, %s)",
                        [(period_id, e.start_date, e.end_date, e.comment) for e in period.excluded_dates],
                    )

    def load_exam_periods(self, keys: Optional[Sequence[Tuple[str, str]]] = None) -> List[ExamPeriod]:
        """Loads exam periods with their excluded dates.
        keys is an optional list of (semester, moed) pairs; the result keeps that order."""
        with self.db.transaction() as cur:
            cur.execute(
                "SELECT p.period_id, p.semester, p.moed, p.start_date, p.end_date, "
                "       e.start_date AS excl_start, e.end_date AS excl_end, e.comment "
                "FROM exam_periods p "
                "LEFT JOIN excluded_dates e ON e.period_id = p.period_id "
                "ORDER BY p.start_date, p.period_id, e.excluded_id"
            )
            rows = cur.fetchall()

        periods: Dict[Tuple[str, str], ExamPeriod] = {}
        for row in rows:
            key = (row["semester"], row["moed"])
            period = periods.get(key)
            if period is None:
                period = ExamPeriod(
                    semester=row["semester"],
                    moed=row["moed"],
                    start_date=row["start_date"],
                    end_date=row["end_date"],
                    excluded_dates=[],
                )
                periods[key] = period
            if row["excl_start"] is not None:
                period.excluded_dates.append(ExcludedDate(
                    start_date=row["excl_start"],
                    end_date=row["excl_end"],
                    comment=row["comment"],
                ))

        if keys is not None:
            return [periods[k] for k in dict.fromkeys(keys) if k in periods]
        return list(periods.values())

    # -------------------------------------------------------- selected programs

    def save_selected_programs(self, program_ids: Sequence[str]) -> None:
        """Replaces the stored selection. Program ids must already exist (foreign key)."""
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM selected_programs")
            if program_ids:
                cur.executemany(
                    "INSERT INTO selected_programs (program_id) VALUES (%s)",
                    [(pid,) for pid in program_ids],
                )

    def load_selected_programs(self) -> List[str]:
        with self.db.transaction() as cur:
            cur.execute("SELECT program_id FROM selected_programs ORDER BY selected_at, program_id")
            return [row["program_id"] for row in cur.fetchall()]

    # ------------------------------------------------------------------ queries

    def get_program_summary(self) -> List[dict]:
        """Per program: how many courses it has and how many of them are mandatory."""
        with self.db.transaction() as cur:
            cur.execute(
                "SELECT cp.program_id, "
                "       COUNT(*) AS total_courses, "
                "       SUM(cp.requirement IN ('Mandatory', 'Obligatory')) AS mandatory_courses "
                "FROM course_programs cp "
                "GROUP BY cp.program_id "
                "ORDER BY cp.program_id"
            )
            return [
                {
                    "program_id": row["program_id"],
                    "total_courses": int(row["total_courses"]),
                    "mandatory_courses": int(row["mandatory_courses"] or 0),
                }
                for row in cur.fetchall()
            ]

    def clear_all(self) -> None:
        """Deletes all data (children first, so foreign keys are respected)."""
        with self.db.transaction() as cur:
            for table in ("selected_programs", "excluded_dates", "exam_periods",
                          "course_programs", "courses", "programs"):
                cur.execute(f"DELETE FROM {table}")
