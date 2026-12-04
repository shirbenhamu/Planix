# Unit tests for the MySQL persistence layer.
# They run without a database server: the PyMySQL connection is replaced by a fake that
# records every SQL statement and returns scripted rows.

from datetime import date

import pytest

from src.database.db_config import DatabaseConfig, get_data_source
from src.database.mysql_connection import MySQLConnectionManager
from src.database.mysql_repository import MySQLRepository
from src.parsers.mysql_parser import MYSQL_SOURCE, MySQLParser
from src.parsers.parser_factory import ParserFactory
from src.MVP.models.course import Course, ProgramCourseInfo
from src.MVP.models.exam_period import ExamPeriod, ExcludedDate


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.lastrowid = 1

    def execute(self, sql, params=()):
        self.conn.executed.append((sql, params))
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError("boom")

    def executemany(self, sql, rows):
        self.conn.executed.append((sql, list(rows)))

    def fetchall(self):
        return self.conn.rows.pop(0) if self.conn.rows else []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, rows=None, fail_on=None):
        self.executed = []
        self.rows = list(rows or [])
        self.fail_on = fail_on
        self.committed = 0
        self.rolled_back = 0
        self.closed = 0

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed += 1


def make_repo(conn):
    manager = MySQLConnectionManager(DatabaseConfig(), connect_fn=lambda **kw: conn)
    return MySQLRepository(manager)


def sample_course():
    return Course(
        course_id="83102", course_name="Physics 1", instructor="Prof. O. Some",
        evaluation_method="Exam",
        program_info=[
            ProgramCourseInfo("83101", 1, "FALL", "Obligatory"),
            ProgramCourseInfo("83102", 1, "FALL", "Elective"),
        ],
    )


# ---------------------------------------------------------------- connection

def test_transaction_commits_and_closes_on_success():
    conn = FakeConnection()
    repo = make_repo(conn)
    with repo.db.transaction() as cur:
        cur.execute("SELECT 1")
    assert conn.committed == 1 and conn.rolled_back == 0 and conn.closed == 1


def test_transaction_rolls_back_on_error():
    conn = FakeConnection(fail_on="DELETE FROM excluded_dates")
    repo = make_repo(conn)
    period = ExamPeriod("FALL", "Aleph", date(2026, 1, 29), date(2026, 3, 11), [])
    with pytest.raises(RuntimeError):
        repo.save_exam_periods([period])
    assert conn.committed == 0 and conn.rolled_back == 1 and conn.closed == 1


def test_schema_file_defines_all_tables():
    statements = MySQLConnectionManager.load_schema_statements()
    tables = ["programs", "courses", "course_programs", "exam_periods",
              "excluded_dates", "selected_programs"]
    for table in tables:
        assert any(f"CREATE TABLE IF NOT EXISTS {table} " in s for s in statements), table
    assert all("ENGINE=InnoDB" in s for s in statements)


def test_config_reads_environment(monkeypatch):
    monkeypatch.setenv("PLANIX_DB_HOST", "db.example")
    monkeypatch.setenv("PLANIX_DB_PORT", "3307")
    monkeypatch.setenv("PLANIX_DB_NAME", "other")
    cfg = DatabaseConfig.from_env()
    assert (cfg.host, cfg.port, cfg.database) == ("db.example", 3307, "other")


def test_default_data_source_is_mysql(monkeypatch):
    monkeypatch.delenv("PLANIX_DATA_SOURCE", raising=False)
    assert get_data_source() == "mysql"
    monkeypatch.setenv("PLANIX_DATA_SOURCE", "TXT")
    assert get_data_source() == "txt"


# ---------------------------------------------------------------- repository

def test_save_courses_uses_parameterized_upserts_in_one_transaction():
    conn = FakeConnection()
    make_repo(conn).save_courses([sample_course()])

    sqls = [sql for sql, _ in conn.executed]
    assert sqls[0].startswith("INSERT IGNORE INTO programs")
    assert "ON DUPLICATE KEY UPDATE" in sqls[1]
    assert sqls[2].startswith("DELETE FROM course_programs")
    assert sqls[3].startswith("INSERT INTO course_programs")
    assert conn.executed[0][1] == [("83101",), ("83102",)]
    assert conn.executed[3][1] == [
        ("83102", "83101", 1, "FALL", "Obligatory"),
        ("83102", "83102", 1, "FALL", "Elective"),
    ]
    assert all("Physics" not in sql for sql in sqls)  # values travel as params, never in SQL text
    assert conn.committed == 1


def test_save_courses_with_empty_list_does_not_connect():
    def explode(**kw):
        raise AssertionError("should not connect")
    repo = MySQLRepository(MySQLConnectionManager(DatabaseConfig(), connect_fn=explode))
    repo.save_courses([])


def test_load_courses_groups_join_rows_and_keeps_requested_order():
    rows = [
        {"course_id": "83101", "course_name": "Calculus", "instructor": "Dr. A",
         "evaluation_method": "Exam", "program_id": "83101", "year": 1,
         "semester": "FALL", "requirement": "Mandatory"},
        {"course_id": "83102", "course_name": "Physics 1", "instructor": "Prof. O. Some",
         "evaluation_method": "Exam", "program_id": "83101", "year": 1,
         "semester": "FALL", "requirement": "Obligatory"},
        {"course_id": "83102", "course_name": "Physics 1", "instructor": "Prof. O. Some",
         "evaluation_method": "Exam", "program_id": "83102", "year": 2,
         "semester": "SPRI", "requirement": "Elective"},
    ]
    conn = FakeConnection(rows=[rows])
    courses = make_repo(conn).load_courses(["83102", "83101"])

    assert [c.course_id for c in courses] == ["83102", "83101"]
    assert courses[0].program_info == [
        ProgramCourseInfo("83101", 1, "FALL", "Obligatory"),
        ProgramCourseInfo("83102", 2, "SPRI", "Elective"),
    ]
    sql, params = conn.executed[0]
    assert "LEFT JOIN course_programs" in sql and "IN (%s, %s)" in sql
    assert params == ("83102", "83101")


def test_load_courses_with_course_without_programs():
    rows = [{"course_id": "1", "course_name": "X", "instructor": "Y", "evaluation_method": "Project",
             "program_id": None, "year": None, "semester": None, "requirement": None}]
    courses = make_repo(FakeConnection(rows=[rows])).load_courses()
    assert courses[0].program_info == []


def test_save_exam_periods_replaces_excluded_dates_for_upserted_period():
    conn = FakeConnection()
    period = ExamPeriod("FALL", "Aleph", date(2026, 1, 29), date(2026, 3, 11),
                        [ExcludedDate(date(2026, 1, 31), date(2026, 1, 31), "Shabat")])
    make_repo(conn).save_exam_periods([period])

    sqls = [sql for sql, _ in conn.executed]
    assert "LAST_INSERT_ID(period_id)" in sqls[0]
    assert sqls[1] == "DELETE FROM excluded_dates WHERE period_id = %s"
    assert conn.executed[2][1] == [(1, date(2026, 1, 31), date(2026, 1, 31), "Shabat")]


def test_load_exam_periods_builds_excluded_dates():
    rows = [
        {"period_id": 1, "semester": "FALL", "moed": "Aleph", "start_date": date(2026, 1, 29),
         "end_date": date(2026, 3, 11), "excl_start": date(2026, 1, 31),
         "excl_end": date(2026, 1, 31), "comment": "Shabat"},
        {"period_id": 1, "semester": "FALL", "moed": "Aleph", "start_date": date(2026, 1, 29),
         "end_date": date(2026, 3, 11), "excl_start": date(2026, 2, 7),
         "excl_end": date(2026, 2, 7), "comment": None},
        {"period_id": 2, "semester": "SPRI", "moed": "Bet", "start_date": date(2026, 7, 1),
         "end_date": date(2026, 7, 20), "excl_start": None, "excl_end": None, "comment": None},
    ]
    periods = make_repo(FakeConnection(rows=[rows])).load_exam_periods()
    assert [(p.semester, p.moed) for p in periods] == [("FALL", "Aleph"), ("SPRI", "Bet")]
    assert len(periods[0].excluded_dates) == 2
    assert periods[1].excluded_dates == []
    assert date(2026, 1, 31) not in periods[0].get_available_dates()


def test_program_summary_aggregates():
    rows = [{"program_id": "83101", "total_courses": 4, "mandatory_courses": 3}]
    conn = FakeConnection(rows=[rows])
    summary = make_repo(conn).get_program_summary()
    assert summary == [{"program_id": "83101", "total_courses": 4, "mandatory_courses": 3}]
    assert "GROUP BY cp.program_id" in conn.executed[0][0]


# -------------------------------------------------------------------- parser

class FakeRepository:
    def __init__(self):
        self.saved_courses = None
        self.saved_periods = None
        self.saved_programs = None

    def save_courses(self, courses):
        self.saved_courses = list(courses)

    def load_courses(self, ids=None):
        return [c for c in (self.saved_courses or []) if ids is None or c.course_id in ids]

    def save_exam_periods(self, periods):
        self.saved_periods = list(periods)

    def load_exam_periods(self, keys=None):
        return list(self.saved_periods or [])

    def save_selected_programs(self, programs):
        self.saved_programs = list(programs)

    def load_selected_programs(self):
        return list(self.saved_programs or [])


def test_mysql_parser_imports_file_into_database_and_reads_back(tmp_path):
    courses_file = tmp_path / "courses.txt"
    courses_file.write_text(
        "$$$$\nPhysics 1\n83102\nProf. O. Some\n83101,1,FALL,Obligatory\nExam\n", encoding="utf-8")
    repo = FakeRepository()
    parser = MySQLParser(repository=repo)

    courses = parser.parse_courses(str(courses_file))

    assert [c.course_id for c in repo.saved_courses] == ["83102"]
    assert courses == repo.saved_courses


def test_mysql_parser_reads_only_from_database_for_mysql_source():
    repo = FakeRepository()
    repo.saved_courses = [sample_course()]
    repo.saved_programs = ["83101"]
    parser = MySQLParser(repository=repo)

    assert parser.parse_courses(MYSQL_SOURCE) == [sample_course()]
    assert parser.parse_selected_programs(MYSQL_SOURCE) == ["83101"]


def test_mysql_parser_still_validates_input_files(tmp_path):
    bad = tmp_path / "courses.txt"
    bad.write_text("$$$$\nPhysics\n83102\nProf\n83101,1,FALL,Obligatory\nQuiz\n", encoding="utf-8")
    repo = FakeRepository()
    with pytest.raises(ValueError):
        MySQLParser(repository=repo).parse_courses(str(bad))
    assert repo.saved_courses is None  # invalid data never reaches the database


# ------------------------------------------------------------------- factory

def test_factory_creates_mysql_parser():
    assert isinstance(ParserFactory.create_parser("mysql"), MySQLParser)


def test_factory_falls_back_to_txt_when_mysql_unreachable(monkeypatch):
    from src.parsers.text_file_parser import TextFileParser
    monkeypatch.setenv("PLANIX_DATA_SOURCE", "mysql")
    monkeypatch.setenv("PLANIX_DB_HOST", "127.0.0.1")
    monkeypatch.setenv("PLANIX_DB_PORT", "1")  # nothing listens here
    monkeypatch.setenv("PLANIX_DB_CONNECT_TIMEOUT", "1")
    assert isinstance(ParserFactory.create_default_parser(), TextFileParser)


def test_factory_honours_txt_setting(monkeypatch):
    from src.parsers.text_file_parser import TextFileParser
    monkeypatch.setenv("PLANIX_DATA_SOURCE", "txt")
    assert isinstance(ParserFactory.create_default_parser(), TextFileParser)
