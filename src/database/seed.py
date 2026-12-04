"""
Creates the Planix schema in MySQL and imports the text input files into it.

    python -m src.database.seed                 # import data/courses.txt + data/exam_periods.txt
    python -m src.database.seed --reset         # wipe all tables first
    python -m src.database.seed --courses my_courses.txt --exam-periods my_periods.txt
"""

import argparse
import sys
from typing import Optional, Sequence

from src.database.mysql_connection import MySQLConnectionManager
from src.database.mysql_repository import MySQLRepository
from src.parsers.text_file_parser import TextFileParser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import Planix text data into MySQL.")
    parser.add_argument("--courses", default="data/courses.txt")
    parser.add_argument("--exam-periods", dest="exam_periods", default="data/exam_periods.txt")
    parser.add_argument("--reset", action="store_true", help="Delete existing data before importing.")
    args = parser.parse_args(argv)

    db = MySQLConnectionManager()
    try:
        db.init_schema()
    except Exception as e:
        print(f"Could not connect to MySQL at {db.config.host}:{db.config.port} ({e}).")
        print("Start it with: docker compose up -d")
        return 1

    repo = MySQLRepository(db)
    if args.reset:
        repo.clear_all()

    text_parser = TextFileParser()
    courses = text_parser.parse_courses(args.courses)
    periods = text_parser.parse_exam_periods(args.exam_periods)
    repo.save_courses(courses)
    repo.save_exam_periods(periods)

    print(f"Imported {len(courses)} courses and {len(periods)} exam periods into "
          f"'{db.config.database}'.")
    for row in repo.get_program_summary():
        print(f"  program {row['program_id']}: {row['total_courses']} courses "
              f"({row['mandatory_courses']} mandatory)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
