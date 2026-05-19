from pathlib import Path

CREATE_TABLES: str = (Path(__file__).parent / "schema.sql").read_text()
