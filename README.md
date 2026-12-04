# Planix

<img src="./images/logo.png" width="300">

GitHub repository: 

https://github.com/shirbenhamu/Planix.git

Jira Project Management:

https://shirbenhamo.atlassian.net/jira/software/projects/PLAN/boards/69?atlOrigin=eyJpIjoiNjYwMDQ0NDEyMjc5NDQwZTllNGM4ZmRhMmE4ZDc5ZmIiLCJwIjoiaiJ9

Presentation:

[https://canva.link/tz751xhsp8qb7r7](https://canva.link/0gfho7y1n4ir21z)

UML Class diagram: In Folder "diagrams".

## Description

Planix is an advanced exam scheduling system designed to help engineering faculties efficiently generate, evaluate, and manage examination timetables while satisfying complex academic constraints. 

Version 34.0 extends the scheduling engine with advanced optimization capabilities, Advanced Scheduling Constraints, Schedule Ranking & Quality Metrics, manual schedule editing, intelligent ranking mechanisms, holiday-aware scheduling, and external calendar integration. The system provides both a command-line interface and a GUI application, allowing users to generate, compare, modify, and export high-quality exam schedules.

**Planix stores its data in a MySQL database.** Courses, academic programs, exam periods, excluded dates and the selected programs are kept in a normalized MySQL 8 schema, and the scheduling engine reads its input from there (see [Database (MySQL)](#database-mysql)).

## Main Features

**Advanced Scheduling Constraints -** Users can define additional scheduling constraints, including minimum gap between mandatory exams, minimum gap between all exams within the same academic program, maximum number of elective exam conflicts, maximum examination span for mandatory courses, maximum number of exams scheduled on the same day.

**Schedule Ranking & Quality Metrics -** Every generated schedule is evaluated using multiple quality metrics. Users can sort schedules according to one or more ranking criteria, allowing them to identify the most balanced examination timetable.

**Deep Search Optimization -** Planix introduces a background optimization engine capable of exploring a significantly larger solution space. During execution, the system continuously searches for better schedules while maintaining only the highest-ranked results in memory.

**Manual Schedule Editing -** Users can manually move exams using drag-and-drop. Every modification is validated against all scheduling constraints before being accepted, ensuring that manually edited schedules remain valid.

**Holiday-Aware Scheduling -** Users may select one or more religions before schedule generation. The system automatically retrieves official holiday dates and prevents exams from being scheduled on those days.

**Export Options -** Selected schedules can be exported either as text files, or standard iCalendar (.ics) files compatible with Google Calendar, Outlook, Apple Calendar, and other calendar applications.

**Flexible Calendar Views -** Schedules can be displayed using monthly and yearly calendar views for improved visualization.

**Multi-Language Support -** The application supports both Hebrew and English user interfaces.

**Dark Mode & Light Mode -** Day and night themes improve accessibility and user comfort.

**Dual Interface Support (GUI & CLI) -** planix supports both a modern Graphical User Interface (GUI) and a Command-Line Interface (CLI).

**Color-Coded Calendar Visualization -** The calendar provides a clear visual distinction between exam types. Mandatory course exams are displayed in one color, while elective course exams are displayed in a different color, allowing users to quickly identify the nature of each exam and better understand the overall schedule at a glance.

## Technical Highlights

**MVP Architecture (Model–View–Presenter) -** The software is built using the MVP architecture to reduce coupling between components, improving separation of concerns, maintainability, and testability.

**MySQL Persistence Layer -** All input data is persisted in MySQL through a Repository layer (PyMySQL) with transactions, parameterized queries, foreign keys, CHECK/UNIQUE constraints and JOIN-based loading. See [Database (MySQL)](#database-mysql).

**Advanced Scheduling Engine -** Version 4.0 introduces an extended scheduling engine capable of validating advanced constraints during schedule generation while maintaining high performance.

**Multi-Process Background Execution -** Computationally intensive scheduling operations execute in separate background processes, keeping the graphical interface fully responsive throughout schedule generation.

**Quality Metrics Engine -** Each generated schedule is automatically evaluated using multiple quality metrics without requiring additional schedule analysis.

**Efficient Result Management -** Schedules are indexed rather than fully loaded into memory, allowing efficient sorting and browsing of large result sets with minimal memory usage.

**Persistent Internal Caching -** The application maintains an internal cache while it is running, enabling fast data reloading and minimizing unnecessary file I/O operations. This supports efficient Persistent Internal Data Handling and improves overall performance.

**Responsive Performance -** The system is optimized to provide fast and responsive user interaction without noticeable delays.

**Scalable System Design -** The architecture is designed to support future feature expansions and additional scheduling functionalities.

**Agile Development Workflow -** The project is managed using Agile methodologies alongside Git version control and Jira task management systems.

## Database (MySQL)

Planix uses **MySQL 8** as its system of record. Text files are only the import format the user picks in the GUI/CLI. Every loaded file is validated, written to MySQL in one transaction, and read back from the database before it reaches the scheduling engine.

### Schema

```
programs ─┬──< course_programs >── courses
          │     (course_id, program_id) PK
          │     year, semester, requirement
          │
          └──< selected_programs

exam_periods ──< excluded_dates
 UNIQUE(semester, moed)
```

| Table | Purpose | Integrity rules |
|---|---|---|
| `courses` | Course id, name, instructor, evaluation method | PK `course_id`, `ENUM` evaluation method |
| `programs` | Academic programs | PK `program_id` |
| `course_programs` | Many-to-many: which program takes which course, in which year/semester, mandatory or elective | Composite PK, FKs with `ON DELETE CASCADE`, `CHECK (year BETWEEN 1 AND 4)`, index on `(program_id, semester)` |
| `exam_periods` | Exam period per semester and moed | `UNIQUE (semester, moed)`, `CHECK (start_date <= end_date)` |
| `excluded_dates` | Dates with no exams (Shabbat, holidays) | FK to `exam_periods` with cascade, `CHECK (start_date <= end_date)` |
| `selected_programs` | The programs chosen for scheduling | FK to `programs` |

The full DDL is in [src/database/schema.sql](src/database/schema.sql).

### Architecture

| Component | Role |
|---|---|
| [`MySQLConnectionManager`](src/database/mysql_connection.py) | Opens connections and provides a `transaction()` context manager: commit on success, rollback on any error |
| [`MySQLRepository`](src/database/mysql_repository.py) | The only code that contains SQL. Maps dataclasses ↔ tables using parameterized queries, `executemany` batches, upserts (`INSERT ... ON DUPLICATE KEY UPDATE`), one `LEFT JOIN` per load (no N+1) and a `GROUP BY` program summary |
| [`MySQLParser`](src/parsers/mysql_parser.py) | Implements the existing `BaseParser` interface (Decorator over `TextFileParser`), so `DataManager`, the engine and the GUI work unchanged |
| [`ParserFactory`](src/parsers/parser_factory.py) | Selects the backend from `PLANIX_DATA_SOURCE` (`mysql` by default) and falls back to text files if the server is unreachable |
| [`seed.py`](src/database/seed.py) | Creates the schema and imports the sample data |

### Setup

```bash
docker compose up -d                 # MySQL 8.4 on localhost:3306 (db/user/password: planix)
pip install -r requirements.txt
python -m src.database.seed          # create tables + import data/courses.txt and data/exam_periods.txt
python -m src.main                   # the GUI now loads and saves through MySQL
```

| Environment variable | Default | Meaning |
|---|---|---|
| `PLANIX_DATA_SOURCE` | `mysql` | `mysql` or `txt` |
| `PLANIX_DB_HOST` / `PLANIX_DB_PORT` | `127.0.0.1` / `3306` | Server address |
| `PLANIX_DB_USER` / `PLANIX_DB_PASSWORD` | `planix` / `planix` | Credentials |
| `PLANIX_DB_NAME` | `planix` | Database name |

### Tests

* `tests/tests_part_5/test_mysql_unit.py` runs without a server. It checks the generated SQL, parameter binding, commit/rollback and the factory fallback.
* `tests/tests_part_5/test_mysql_integration.py` runs against a real MySQL server, with a separate database for each pytest-xdist worker. It checks round trips, upserts, and that foreign keys, CHECK constraints and cascades are enforced. When no server is running these tests are skipped.
* In GitHub Actions, CI starts a MySQL 8.4 service container, so every pull request runs the integration tests against real MySQL.

## Launching
| Command | Description | 
|---|---|
|`pip install -r requirements.txt` |Install Dependencies|
|`python -m src.main` |Run the GUI version|
|`docker compose up -d` |Start the MySQL database|
|`python -m src.database.seed` |Create the MySQL schema and import the sample data (`--reset` to wipe first)|
|`python -m src.cli --source mysql --programs 83101,83102` |Run the file-based version reading all input from MySQL|
|`python -m src.cli --programs 83101,83102` |Run the file-based version with specific programs|
|`python -m src.cli --config my_config.json` |Run fully from a JSON config file (programs, sort, constraints and window all defined in one file)|
|`python -m src.cli --programs 83101,83102 --courses data/courses.csv` |Run with a specific courses input file|
|`python -m src.cli --programs 83101,83102 --exam-periods data/dates.csv` |Run with a specific exam-periods (dates) input file|
|`python -m src.cli --programs 83101,83102 --sort max_exams_per_day,min_gap_mandatory --window 5` |Run the file-based version with custom sorting - primary sort by maximum exams per day, then by minimum mandatory exam gap, showing only the top 5 results|
|`python -m src.cli --programs 83101,83102 --output my_results.txt` |Run the file-based version and save the output to a file|
|`python -m src.cli --programs 83101,83102 --work-file raw_results.txt` |Choose where the raw generated results are written (intermediate file)|
|`python -m src.cli --programs 83101,83102 --ascending` |Run with ascending sorting (lowest values first)|
|`python -m src.cli --programs 83101,83102 --max-exams-per-day 1` |Run the file-based versionwith a constraint of at most 1 exam per day|
|`python -m src.cli --programs 83101,83102 --min-days-mandatory 3` |Run the file-based version with a minimum gap of 3 days between mandatory exams|
|`python -m src.cli --programs 83101,83102 --min-days-any 2` |Run with a minimum gap of 2 days between any two exams|
|`python -m src.cli --programs 83101,83102 --max-elective-conflicts 0` |Run with a constraint on the maximum number of elective–elective conflicts allowed|
|`python -m src.cli --programs 83101,83102 --span-mandatory 14` |Run with a maximum span (in days) between the first and last mandatory exam|
|`python -m src.cli --programs 83101,83102 --max-exams-per-day 1 --min-days-mandatory 3 --window 1` |Run the file-based version with multiple constraints simultaneously|
|`python -m src.cli --programs 83101,83102 --sort max_exams_per_day,avg_gap_all --ascending --window 10 --max-exams-per-day 2 --min-days-mandatory 2 --output top_schedules.txt` |Run with all options together - custom sorting, constraints, and output to a file|
|`python -m pytest tests/tests_part_3 -q` |Run version 3.0 tests|
|`python -m pytest tests/tests_part_4 -q` |Run version 4.0 tests|
|`python -m pytest tests/tests_part_5 -q` |Run the MySQL tests|
|`python -m pytest tests` |Run all the tests|

## Running Example

**Constraint Selection**

![pic1](./images/constraintSelection.png)

**Sort Order Selection**

![pic1](./images/sortOrderSelection.png)

**Manual Edit Feature**

![pic1](./images/manualEdit.png)

**Calendar Export**

![pic1](./images/calendarExport.png)

![pic1](./images/export.png)

**Religious Exclusions**

![pic1](./images/religiousExclusions.png)

**Advanced Search**

![pic1](./images/advancedSearch.png)

**file-based version (CLI)**

![pic1](./images/cli.png)


**Running the tests**

![pic1](./images/runningTests3.png)
