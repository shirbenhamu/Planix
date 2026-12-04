# MySQLParser - a BaseParser backed by MySQL (Decorator over TextFileParser).
#
# Text files remain the import format the user picks in the GUI/CLI, but MySQL is the
# system of record:
#   * parse_xxx("some_file.txt")  -> the file is validated by TextFileParser, written to MySQL
#                                    in one transaction, and the objects are read back from MySQL.
#   * parse_xxx(MYSQL_SOURCE)     -> nothing is read from disk; everything stored in MySQL is returned.
#
# Because it implements BaseParser, DataManager, the scheduling engine and the GUI work with it
# without any change (Open/Closed principle).

from typing import List, Optional

import pymysql

from src.database.mysql_repository import MySQLRepository
from src.parsers.base_parser import BaseParser
from src.parsers.text_file_parser import TextFileParser
from src.MVP.models.course import Course
from src.MVP.models.exam_period import ExamPeriod

MYSQL_SOURCE = "mysql://planix"


class MySQLParser(BaseParser):
    def __init__(self, repository: Optional[MySQLRepository] = None,
                 file_parser: Optional[BaseParser] = None):
        self.repository = repository or MySQLRepository()
        self.file_parser = file_parser or TextFileParser()

    @staticmethod
    def _is_db_source(path: Optional[str]) -> bool:
        return not path or path == MYSQL_SOURCE

    def parse_courses(self, file_path: str) -> List[Course]:
        if self._is_db_source(file_path):
            return self.repository.load_courses()
        courses = self.file_parser.parse_courses(file_path)
        self.repository.save_courses(courses)
        return self.repository.load_courses([c.course_id for c in courses])

    def parse_exam_periods(self, file_path: str) -> List[ExamPeriod]:
        if self._is_db_source(file_path):
            return self.repository.load_exam_periods()
        periods = self.file_parser.parse_exam_periods(file_path)
        self.repository.save_exam_periods(periods)
        return self.repository.load_exam_periods([(p.semester, p.moed) for p in periods])

    def parse_selected_programs(self, file_path: str) -> List[str]:
        if self._is_db_source(file_path):
            return self.repository.load_selected_programs()
        programs = self.file_parser.parse_selected_programs(file_path)
        try:
            self.repository.save_selected_programs(programs)
        except pymysql.IntegrityError as e:
            # Foreign key violation: a selected program has no courses in the database
            raise ValueError(f"Error: Selected program ID does not exist in the course data. ({e})")
        return programs
