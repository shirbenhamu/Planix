# Integration tests against a real MySQL server (docker compose up -d, or the CI service).
# Each pytest-xdist worker gets its own throw-away database, created with the root account.
# Skipped when no server is reachable, unless PLANIX_REQUIRE_MYSQL=1 (set in CI).

import os
from dataclasses import replace
from datetime import date

import pymysql
import pytest

from src.data_manager import DataManager
from src.database.db_config import DatabaseConfig
from src.database.mysql_connection import MySQLConnectionManager
from src.database.mysql_repository import MySQLRepository
from src.parsers.mysql_parser import MYSQL_SOURCE, MySQLParser
from src.parsers.text_file_parser import TextFileParser
from src.MVP.models.exam_period import ExamPeriod, ExcludedDate

ROOT_PASSWORD = os.getenv("PLANIX_TEST_DB_ROOT_PASSWORD", "planix-root")


@pytest.fixture(scope="module")
def db():
    base = DatabaseConfig.from_env()
    test_db = f"planix_test_{os.getenv('PYTEST_XDIST_WORKER', 'master')}"
    try:
        root = pymysql.connect(host=base.host, port=base.port, user="root",
                               password=ROOT_PASSWORD, connect_timeout=2, autocommit=True)
    except pymysql.MySQLError as e:
        if os.getenv("PLANIX_REQUIRE_MYSQL") == "1":
            raise
        pytest.skip(f"MySQL not available: {e}")

    with root.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{test_db}`")
        cur.execute(f"CREATE DATABASE `{test_db}` CHARACTER SET utf8mb4")
    manager = MySQLConnectionManager(replace(base, user="root", password=ROOT_PASSWORD, database=test_db))
    manager.init_schema()
    yield manager
    with root.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{test_db}`")
    root.close()


@pytest.fixture
def repo(db):
    repository = MySQLRepository(db)
    repository.clear_all()
    return repository


def test_courses_round_trip_matches_text_parser(repo):
    courses = TextFileParser().parse_courses("data/courses.txt")
    repo.save_courses(courses)
    loaded = repo.load_courses([c.course_id for c in courses])

    def key(c):
        return (c.course_id, c.course_name, c.instructor, c.evaluation_method,
                sorted((p.program_id, p.year, p.semester, p.requirement) for p in c.program_info))
    assert [key(c) for c in loaded] == [key(c) for c in courses]


def test_exam_periods_round_trip(repo):
    periods = TextFileParser().parse_exam_periods("data/exam_periods.txt")
    repo.save_exam_periods(periods)
    loaded = repo.load_exam_periods([(p.semester, p.moed) for p in periods])
    assert loaded == periods


def test_saving_twice_updates_instead_of_duplicating(repo):
    period = ExamPeriod("FALL", "Aleph", date(2026, 1, 1), date(2026, 1, 31),
                        [ExcludedDate(date(2026, 1, 3), date(2026, 1, 3), "Shabat")])
    repo.save_exam_periods([period])
    changed = ExamPeriod("FALL", "Aleph", date(2026, 1, 5), date(2026, 2, 5), [])
    repo.save_exam_periods([changed])
    assert repo.load_exam_periods() == [changed]


def test_foreign_key_rejects_unknown_selected_program(repo):
    with pytest.raises(pymysql.IntegrityError):
        repo.save_selected_programs(["99999"])


def test_check_constraint_rejects_inverted_date_range(repo):
    bad = ExamPeriod("SPRI", "Bet", date(2026, 5, 1), date(2026, 4, 1), [])
    with pytest.raises(pymysql.MySQLError):
        repo.save_exam_periods([bad])
    assert repo.load_exam_periods() == []  # transaction rolled back


def test_deleting_course_cascades_to_program_links(repo, db):
    repo.save_courses(TextFileParser().parse_courses("data/courses.txt"))
    with db.transaction() as cur:
        cur.execute("DELETE FROM courses")
        cur.execute("SELECT COUNT(*) AS n FROM course_programs")
        assert cur.fetchone()["n"] == 0


def test_data_manager_end_to_end_with_mysql_parser(repo):
    parser = MySQLParser(repository=repo)
    DataManager._instance = None
    try:
        manager = DataManager(parser)
        manager.load_data("data/courses.txt", "data/exam_periods.txt", "data/selected_programs.txt")
        file_course_ids = {c.course_id for c in TextFileParser().parse_courses("data/courses.txt")}
        assert {c.course_id for c in manager.get_courses()} == file_course_ids

        # A fresh run can now load everything straight from MySQL, with no input files
        DataManager._instance = None
        from_db = DataManager(MySQLParser(repository=repo))
        from_db.load_data(MYSQL_SOURCE, MYSQL_SOURCE, MYSQL_SOURCE)
        assert {c.course_id for c in from_db.get_courses()} == file_course_ids
        assert len(from_db.get_exam_periods()) == len(manager.get_exam_periods())
    finally:
        DataManager._instance = None


def test_program_summary_counts_courses(repo):
    courses = TextFileParser().parse_courses("data/courses.txt")
    repo.save_courses(courses)
    summary = {row["program_id"]: row["total_courses"] for row in repo.get_program_summary()}
    expected = {}
    for c in courses:
        for p in c.program_info:
            expected[p.program_id] = expected.get(p.program_id, 0) + 1
    assert summary == expected
