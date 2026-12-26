import os
import sys

# OTH includes
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))) # ./../../
from scripts import Config, Shared
from scripts.Shared import connect_to_database

previous_year, _ = Shared.get_week_vars()

current_year = previous_year + 1

query = """
    INSERT INTO Leagues (id, year, name, commish, tier)
    SELECT id, %s, name, commish, tier
    FROM Leagues
    WHERE year = %s
"""

db = connect_to_database()

try:
    with db.cursor() as cursor:
        leagues_added = cursor.execute(query, (current_year, previous_year))
    db.commit()
    print(f"Added {leagues_added} leagues for {current_year}.")
except Exception:
    db.rollback()
    raise
finally:
    db.close()
