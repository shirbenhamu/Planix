from src.parsers.base_parser import BaseParser
from src.parsers.text_file_parser import TextFileParser

class ParserFactory:
    # Static method to create a parser instance based on the specified source type
    @staticmethod
    def create_parser(file_type: str) -> BaseParser:
        if file_type.lower() == "txt":
            return TextFileParser()

        if file_type.lower() == "mysql":
            # Imported lazily so the txt mode works even when PyMySQL is not installed
            from src.parsers.mysql_parser import MySQLParser
            return MySQLParser()

        raise ValueError(f"Unsupported file type: {file_type}")

    # Picks the configured backend (PLANIX_DATA_SOURCE, default 'mysql').
    # If MySQL is selected but the server is unreachable, falls back to text files
    # so the application still starts.
    @staticmethod
    def create_default_parser() -> BaseParser:
        from src.database.db_config import get_data_source
        source = get_data_source()
        if source != "mysql":
            return ParserFactory.create_parser(source)

        try:
            from src.database.mysql_connection import MySQLConnectionManager
            db = MySQLConnectionManager()
            db.init_schema()
            print(f"[Database] Connected to MySQL at {db.config.host}:{db.config.port}/{db.config.database}")
            return ParserFactory.create_parser("mysql")
        except Exception as e:
            print(f"[Database] MySQL unavailable ({e}). Falling back to text files.")
            return ParserFactory.create_parser("txt")
