-- Planix MySQL schema (MySQL 8.x, InnoDB, utf8mb4)
-- Normalized to 3NF: a course belongs to many programs (many-to-many through
-- course_programs), and an exam period owns many excluded date ranges.

CREATE TABLE IF NOT EXISTS programs (
    program_id  CHAR(5)      NOT NULL,
    PRIMARY KEY (program_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS courses (
    course_id          VARCHAR(16)  NOT NULL,
    course_name        VARCHAR(255) NOT NULL,
    instructor         VARCHAR(255) NOT NULL,
    evaluation_method  ENUM('Exam', 'Project', 'Attendance') NOT NULL,
    created_at         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (course_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Junction table: which program takes which course, in which year/semester,
-- and whether it is mandatory or elective for that program.
CREATE TABLE IF NOT EXISTS course_programs (
    course_id    VARCHAR(16) NOT NULL,
    program_id   CHAR(5)     NOT NULL,
    year         TINYINT UNSIGNED NOT NULL,
    semester     ENUM('FALL', 'SPRI', 'SUMM') NOT NULL,
    requirement  ENUM('Mandatory', 'Elective', 'Obligatory') NOT NULL,
    PRIMARY KEY (course_id, program_id),
    KEY idx_course_programs_program (program_id, semester),
    CONSTRAINT fk_cp_course  FOREIGN KEY (course_id)  REFERENCES courses (course_id)  ON DELETE CASCADE,
    CONSTRAINT fk_cp_program FOREIGN KEY (program_id) REFERENCES programs (program_id) ON DELETE CASCADE,
    CONSTRAINT chk_cp_year CHECK (year BETWEEN 1 AND 4)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS exam_periods (
    period_id   INT UNSIGNED NOT NULL AUTO_INCREMENT,
    semester    ENUM('FALL', 'SPRI', 'SUMM') NOT NULL,
    moed        ENUM('Aleph', 'Bet', 'Gimel') NOT NULL,
    start_date  DATE NOT NULL,
    end_date    DATE NOT NULL,
    PRIMARY KEY (period_id),
    UNIQUE KEY uq_exam_periods_semester_moed (semester, moed),
    CONSTRAINT chk_period_range CHECK (start_date <= end_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Date ranges inside an exam period in which no exam may be scheduled
-- (Shabbat, holidays, etc.).
CREATE TABLE IF NOT EXISTS excluded_dates (
    excluded_id  INT UNSIGNED NOT NULL AUTO_INCREMENT,
    period_id    INT UNSIGNED NOT NULL,
    start_date   DATE NOT NULL,
    end_date     DATE NOT NULL,
    comment      VARCHAR(255) NULL,
    PRIMARY KEY (excluded_id),
    KEY idx_excluded_period (period_id),
    CONSTRAINT fk_excluded_period FOREIGN KEY (period_id) REFERENCES exam_periods (period_id) ON DELETE CASCADE,
    CONSTRAINT chk_excluded_range CHECK (start_date <= end_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- The programs the user chose to schedule (up to 5).
CREATE TABLE IF NOT EXISTS selected_programs (
    program_id   CHAR(5)   NOT NULL,
    selected_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (program_id),
    CONSTRAINT fk_selected_program FOREIGN KEY (program_id) REFERENCES programs (program_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
